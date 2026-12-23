from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from app import db
from app.models import Hotel, HotelBooking
from app.utils import generate_booking_id
from datetime import date, timedelta, datetime

hotels_bp = Blueprint('hotels', __name__)


@hotels_bp.route('/')
def index():
    city       = request.args.get('city', '').strip()
    check_in   = request.args.get('check_in',  (date.today() + timedelta(days=1)).isoformat())
    check_out  = request.args.get('check_out', (date.today() + timedelta(days=2)).isoformat())
    guests     = request.args.get('guests', 2, type=int)
    star_rating = request.args.get('star_rating', '')
    price_range = request.args.get('price_range', '')
    sort_by    = request.args.get('sort_by', 'popularity')

    query = Hotel.query.filter_by(status='active')
    if city:
        query = query.filter(Hotel.city.ilike(f'%{city}%'))
    if star_rating:
        try:
            query = query.filter_by(star_rating=int(star_rating))
        except ValueError:
            pass

    if sort_by == 'price_low':
        query = query.order_by(Hotel.min_price.asc())
    elif sort_by == 'price_high':
        query = query.order_by(Hotel.min_price.desc())
    elif sort_by == 'rating':
        query = query.order_by(Hotel.rating.desc())
    else:
        query = query.order_by(Hotel.featured.desc(), Hotel.rating.desc())

    hotels = query.limit(200).all()

    return render_template('hotels/index.html',
                           hotels=hotels, city=city,
                           check_in=check_in, check_out=check_out,
                           guests=guests, star_rating=star_rating,
                           price_range=price_range, sort_by=sort_by)


@hotels_bp.route('/<int:hotel_id>')
def detail(hotel_id):
    hotel = Hotel.query.get_or_404(hotel_id)
    from app.models import HotelRoom
    rooms = HotelRoom.query.filter_by(hotel_id=hotel_id)\
        .order_by(HotelRoom.floor, HotelRoom.room_number).all()
    return render_template('hotels/detail.html',
                           hotel=hotel,
                           rooms=rooms,
                           today=date.today().isoformat())


@hotels_bp.route('/book/<int:hotel_id>', methods=['POST'])
@login_required
def book(hotel_id):
    hotel = Hotel.query.get_or_404(hotel_id)
    check_in_str  = request.form.get('check_in', '')
    check_out_str = request.form.get('check_out', '')
    guests    = request.form.get('guests', 1, type=int)
    room_type = request.form.get('room_type', 'standard')

    try:
        ci = datetime.strptime(check_in_str,  '%Y-%m-%d').date()
        co = datetime.strptime(check_out_str, '%Y-%m-%d').date()
        if co <= ci:
            flash('Check-out must be after check-in.', 'danger')
            return redirect(url_for('hotels.detail', hotel_id=hotel_id))
        nights = (co - ci).days
    except ValueError:
        flash('Invalid dates. Please try again.', 'danger')
        return redirect(url_for('hotels.detail', hotel_id=hotel_id))

    base = float(hotel.min_price)
    multiplier = {'standard': 1.0, 'deluxe': 1.4, 'suite': 2.0}.get(room_type, 1.0)
    total_amount = round(base * multiplier * nights, 2)

    hb = HotelBooking(
        booking_id=generate_booking_id(),
        user_id=current_user.id,
        hotel_id=hotel_id,
        check_in=ci, check_out=co,
        guests=guests, room_type=room_type,
        total_amount=total_amount,
        booking_status='pending',
        payment_status='pending',
    )
    db.session.add(hb)
    db.session.commit()
    # Redirect to hotel payment page
    return redirect(url_for('hotels.payment', booking_id=hb.id))


@hotels_bp.route('/booking/<int:booking_id>')
@login_required
def booking_detail(booking_id):
    hb = HotelBooking.query.filter_by(
        id=booking_id, user_id=current_user.id
    ).first_or_404()
    return render_template('hotels/booking_detail.html', booking=hb)


@hotels_bp.route('/payment/<int:booking_id>')
@login_required
def payment(booking_id):
    hb = HotelBooking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    if hb.payment_status == 'paid':
        return redirect(url_for('hotels.booking_detail', booking_id=booking_id))
    hotel = Hotel.query.get(hb.hotel_id)
    # Bill breakdown
    base = float(hb.total_amount)
    gst  = round(base * 0.12, 2)   # 12% GST for hotels
    total = round(base + gst, 2)
    bill = dict(base=base, gst=gst, total=total)
    from flask import current_app
    return render_template('hotels/payment.html',
                           booking=hb, hotel=hotel, bill=bill,
                           razorpay_key=current_app.config.get('RAZORPAY_KEY_ID', ''))


@hotels_bp.route('/payment/confirm/<int:booking_id>', methods=['POST'])
@login_required
def confirm_payment(booking_id):
    hb = HotelBooking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    method = request.form.get('method', 'upi')
    if hb.payment_status == 'pending':
        hb.payment_status = 'paid'
        hb.booking_status = 'confirmed'
        db.session.commit()
        flash('Hotel booking confirmed! Enjoy your stay.', 'success')
    return redirect(url_for('hotels.booking_detail', booking_id=booking_id))


@hotels_bp.route('/payment/create-order/<int:booking_id>', methods=['POST'])
@login_required
def create_razorpay_order(booking_id):
    from flask import jsonify, current_app
    from app.razorpay_client import RazorpayClient
    from app.utils import generate_order_id

    hb = HotelBooking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    hotel = Hotel.query.get(hb.hotel_id)

    base = float(hb.total_amount)
    gst  = round(base * 0.12, 2)
    total = round(base + gst, 2)
    amount_paise = int(total * 100)

    try:
        client = RazorpayClient(
            current_app.config['RAZORPAY_KEY_ID'],
            current_app.config['RAZORPAY_KEY_SECRET']
        )
        order = client.create_order(
            amount=amount_paise,
            receipt=generate_order_id('HTL'),
            notes={'hotel_booking_id': str(hb.id),
                   'hotel': hotel.hotel_name if hotel else ''}
        )
        return jsonify({'order_id': order['id'], 'amount': amount_paise, 'currency': 'INR'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@hotels_bp.route('/payment/razorpay-callback/<int:booking_id>', methods=['POST'])
@login_required
def razorpay_callback(booking_id):
    import hashlib, hmac as hmac_lib
    from flask import current_app
    hb = HotelBooking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()

    rz_order_id   = request.form.get('razorpay_order_id', '')
    rz_payment_id = request.form.get('razorpay_payment_id', '')
    rz_signature  = request.form.get('razorpay_signature', '')

    secret = current_app.config['RAZORPAY_KEY_SECRET'].encode()
    msg    = f"{rz_order_id}|{rz_payment_id}".encode()
    expected = hmac_lib.new(secret, msg, hashlib.sha256).hexdigest()

    if hmac_lib.compare_digest(expected, rz_signature):
        hb.payment_status = 'paid'
        hb.booking_status = 'confirmed'
        db.session.commit()
        flash('Payment successful! Hotel booking confirmed.', 'success')
        return redirect(url_for('hotels.booking_detail', booking_id=booking_id))
    else:
        flash('Payment verification failed. Please try again.', 'danger')
        return redirect(url_for('hotels.payment', booking_id=booking_id))
