from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from app import db
from app.models import Booking, Bus, BusRoute, SeatAvailability
from app.utils import generate_booking_id
from datetime import datetime

booking_bp = Blueprint('booking', __name__)


@booking_bp.route('/create', methods=['POST'])
@login_required
def create():
    route_id = request.form.get('route_id', type=int)
    bus_id = request.form.get('bus_id', type=int)
    travel_date = request.form.get('travel_date')
    seats = request.form.getlist('seats')

    if not all([route_id, bus_id, travel_date, seats]):
        flash('Missing booking details.', 'danger')
        return redirect(url_for('buses.search'))

    route = BusRoute.query.get_or_404(route_id)
    total_amount = float(route.fare) * len(seats)

    booking = Booking(
        booking_id=generate_booking_id(),
        user_id=current_user.id,
        bus_id=bus_id,
        route_id=route_id,
        travel_date=datetime.strptime(travel_date, '%Y-%m-%d').date(),
        seats_booked=','.join(seats),
        total_seats=len(seats),
        total_amount=total_amount,
        booking_status='pending',
        payment_status='pending',
    )
    db.session.add(booking)
    db.session.flush()  # get booking.id before commit

    # Save passenger details if provided
    from app.models import Passenger
    for i, seat in enumerate(seats):
        name = request.form.get(f'pax_name_{i}', '').strip()
        age = request.form.get(f'pax_age_{i}', type=int)
        gender = request.form.get(f'pax_gender_{i}', 'male')
        if name:
            db.session.add(Passenger(
                booking_id=booking.id,
                seat_number=seat,
                name=name, age=age, gender=gender
            ))

    # Mark seats as unavailable
    for seat in seats:
        existing = SeatAvailability.query.filter_by(
            bus_id=bus_id, travel_date=travel_date, seat_number=seat
        ).first()
        if existing:
            existing.is_available = False
            existing.booking_id = booking.id
        else:
            sa = SeatAvailability(
                bus_id=bus_id,
                travel_date=travel_date,
                seat_number=seat,
                is_available=False,
                booking_id=booking.id,
            )
            db.session.add(sa)

    db.session.commit()
    return redirect(url_for('payment.checkout', booking_id=booking.id))


@booking_bp.route('/<int:booking_id>')
@login_required
def detail(booking_id):
    booking = Booking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    route = BusRoute.query.get(booking.route_id)
    bus = Bus.query.get(booking.bus_id)
    return render_template('booking/detail.html', booking=booking, route=route, bus=bus)


@booking_bp.route('/history')
@login_required
def history():
    bookings = (
        Booking.query
        .filter_by(user_id=current_user.id)
        .order_by(Booking.booking_date.desc())
        .all()
    )
    # Attach route/bus objects for template use
    for b in bookings:
        b._route = BusRoute.query.get(b.route_id)
        b._bus = Bus.query.get(b.bus_id)
    return render_template('booking/history.html', bookings=bookings)


@booking_bp.route('/cancel/<int:booking_id>', methods=['POST'])
@login_required
def cancel(booking_id):
    booking = Booking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    if booking.booking_status not in ('confirmed', 'pending'):
        flash('This booking cannot be cancelled.', 'danger')
        return redirect(url_for('booking.history'))

    # Refund policy based on hours before travel
    from datetime import datetime, date as dt_date
    travel_dt = datetime.combine(booking.travel_date, datetime.min.time())
    hours_left = (travel_dt - datetime.utcnow()).total_seconds() / 3600

    if hours_left >= 24:
        refund_pct = 80
    elif hours_left >= 6:
        refund_pct = 50
    else:
        refund_pct = 0

    refund_amount = round(float(booking.total_amount) * refund_pct / 100, 2)

    booking.booking_status = 'cancelled'
    SeatAvailability.query.filter_by(booking_id=booking_id).update(
        {'is_available': True, 'booking_id': None}
    )
    db.session.commit()

    if refund_pct > 0:
        flash(f'Booking cancelled. Refund of ₹{refund_amount} ({refund_pct}%) will be processed in 5-7 days.', 'success')
    else:
        flash('Booking cancelled. No refund applicable (less than 6 hours before travel).', 'warning')
    return redirect(url_for('booking.history'))
