from flask import Blueprint, request, jsonify, flash, redirect, url_for
from flask_login import login_required, current_user
from app import db
from app.models import BusReview, Booking, Bus
from sqlalchemy import func

reviews_bp = Blueprint('reviews', __name__)


@reviews_bp.route('/submit', methods=['POST'])
@login_required
def submit():
    bus_id = request.form.get('bus_id', type=int)
    booking_id = request.form.get('booking_id', type=int)
    rating = request.form.get('rating', type=int)
    comment = request.form.get('comment', '').strip()

    if not bus_id or not rating or rating not in range(1, 6):
        flash('Invalid review data.', 'danger')
        return redirect(url_for('booking.history'))

    # Only allow review if booking is completed/confirmed
    booking = Booking.query.filter_by(
        id=booking_id, user_id=current_user.id
    ).first()
    if not booking:
        flash('Booking not found.', 'danger')
        return redirect(url_for('booking.history'))

    # Check if already reviewed
    existing = BusReview.query.filter_by(
        bus_id=bus_id, user_id=current_user.id, booking_id=booking_id
    ).first()
    if existing:
        flash('You have already reviewed this bus.', 'warning')
        return redirect(url_for('booking.detail', booking_id=booking_id))

    review = BusReview(
        bus_id=bus_id, user_id=current_user.id,
        booking_id=booking_id, rating=rating, comment=comment
    )
    db.session.add(review)

    # Update bus average rating
    bus = Bus.query.get(bus_id)
    if bus:
        avg = db.session.query(func.avg(BusReview.rating)).filter_by(bus_id=bus_id).scalar()
        count = BusReview.query.filter_by(bus_id=bus_id).count()
        bus.rating = round(float(avg or rating), 1)
        bus.total_reviews = count + 1

    db.session.commit()
    flash('Thank you for your review!', 'success')
    return redirect(url_for('booking.detail', booking_id=booking_id))


@reviews_bp.route('/bus/<int:bus_id>')
def bus_reviews(bus_id):
    reviews = BusReview.query.filter_by(bus_id=bus_id)\
        .order_by(BusReview.created_at.desc()).limit(20).all()
    return jsonify([{
        'rating': r.rating,
        'comment': r.comment,
        'user': r.reviewer.full_name if r.reviewer else 'User',
        'date': r.created_at.strftime('%d %b %Y')
    } for r in reviews])
