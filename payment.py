import hashlib
import hmac as hmac_lib
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from app import db
from app.models import Booking, Payment, BusRoute, Bus, User
from app.utils import generate_order_id
from app.razorpay_client import RazorpayClient

payment_bp = Blueprint('payment', __name__)


def get_razorpay_client():
    try:
        return RazorpayClient(
            current_app.config['RAZORPAY_KEY_ID'],
            current_app.config['RAZORPAY_KEY_SECRET']
        )
    except Exception:
        return None


def _send_whatsapp_notifications(booking, route, bus, user):
    """Send ticket + bill to user's WhatsApp. Never raises — always silent on failure."""
    if not user or not user.phone:
        return
    try:
        from app.services.whatsapp import send_ticket, send_payment_bill
        send_ticket(user.phone, booking, route, bus)
        send_payment_bill(user.phone, booking, route, bus)
    except Exception:
        pass  # Never block payment flow


def _bill_breakdown(amount: float) -> dict:
    """amount is the raw base fare stored in booking.total_amount"""
    base = round(amount, 2)
    gst = round(base * 0.05, 2)
    convenience = 30.0
    total = round(base + gst + convenience, 2)
    return dict(base=base, gst=gst, convenience=convenience, total=total)


@payment_bp.route('/checkout/<int:booking_id>')
@login_required
def checkout(booking_id):
    booking = Booking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    route = BusRoute.query.get(booking.route_id)
    bus = Bus.query.get(booking.bus_id)
    bill = _bill_breakdown(float(booking.total_amount))
    return render_template(
        'payment/checkout.html',
        booking=booking, route=route, bus=bus, bill=bill,
        razorpay_key=current_app.config['RAZORPAY_KEY_ID']
    )


@payment_bp.route('/razorpay/create-order', methods=['POST'])
@login_required
def razorpay_create_order():
    data = request.get_json(force=True)
    booking_id = data.get('booking_id')
    booking = Booking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    client = get_razorpay_client()
    if not client:
        return jsonify({'error': 'Payment gateway not configured'}), 500
    bill = _bill_breakdown(float(booking.total_amount))
    amount_paise = int(bill['total'] * 100)
    try:
        rz_order = client.create_order(
            amount=amount_paise,
            receipt=generate_order_id(),
            notes={'booking_id': str(booking.id)}
        )
        return jsonify({'order_id': rz_order['id'], 'amount': amount_paise, 'currency': 'INR'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@payment_bp.route('/razorpay/callback', methods=['POST'])
@login_required
def razorpay_callback():
    rz_order_id = request.form.get('razorpay_order_id', '')
    rz_payment_id = request.form.get('razorpay_payment_id', '')
    rz_signature = request.form.get('razorpay_signature', '')
    booking_id = request.form.get('booking_id', type=int)
    secret = current_app.config['RAZORPAY_KEY_SECRET'].encode()
    msg = f"{rz_order_id}|{rz_payment_id}".encode()
    expected = hmac_lib.new(secret, msg, hashlib.sha256).hexdigest()
    booking = Booking.query.get_or_404(booking_id)
    if hmac_lib.compare_digest(expected, rz_signature):
        _confirm_booking(booking, 'razorpay', rz_payment_id, rz_order_id)
        return redirect(url_for('payment.success', booking_id=booking.id))
    else:
        booking.payment_status = 'failed'
        db.session.commit()
        flash('Payment verification failed.', 'danger')
        return redirect(url_for('payment.checkout', booking_id=booking.id))


@payment_bp.route('/confirm/<int:booking_id>', methods=['POST'])
@login_required
def confirm_manual(booking_id):
    booking = Booking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    method = request.form.get('method', 'upi')
    if booking.payment_status == 'pending':
        _confirm_booking(booking, method)
    return redirect(url_for('payment.success', booking_id=booking.id))


def _confirm_booking(booking, method, payment_id='', order_id=''):
    booking.payment_status = 'paid'
    booking.booking_status = 'confirmed'
    booking.payment_method = method
    bill = _bill_breakdown(float(booking.total_amount))
    db.session.add(Payment(
        booking_id=booking.id,
        payment_id=payment_id,
        order_id=order_id,
        amount=bill['total'],
        payment_method=method,
        payment_status='success',
        payment_gateway=method,
    ))
    db.session.commit()
    # Earn loyalty points
    try:
        from app.models import LoyaltyPoints
        pts = LoyaltyPoints.earn(booking.user_id, bill['total'])
        db.session.commit()
    except Exception:
        pass
    # Send WhatsApp notifications
    route = BusRoute.query.get(booking.route_id)
    bus = Bus.query.get(booking.bus_id)
    user = User.query.get(booking.user_id)
    _send_whatsapp_notifications(booking, route, bus, user)
    # Send email
    try:
        from app.services.email_service import send_booking_email
        send_booking_email(booking, route, bus, user)
    except Exception:
        pass


@payment_bp.route('/success/<int:booking_id>')
@login_required
def success(booking_id):
    booking = Booking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    route = BusRoute.query.get(booking.route_id)
    bus = Bus.query.get(booking.bus_id)
    bill = _bill_breakdown(float(booking.total_amount))
    return render_template('payment/success.html',
                           booking=booking, route=route, bus=bus, bill=bill)


@payment_bp.route('/failed/<int:booking_id>')
@login_required
def failed(booking_id):
    booking = Booking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    return render_template('payment/failed.html', booking=booking)
