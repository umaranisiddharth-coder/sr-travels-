from flask import Blueprint, render_template, request, flash, redirect, url_for
from flask_login import login_required, current_user
from sqlalchemy import func
from app import db
from app.models import Booking, BusRoute, Bus, User
from datetime import date

user_bp = Blueprint('user', __name__)


@user_bp.route('/dashboard')
@login_required
def dashboard():
    uid = current_user.id
    stats = {
        'total_bookings': Booking.query.filter_by(user_id=uid).count(),
        'completed_trips': Booking.query.filter_by(user_id=uid, booking_status='completed').count(),
        'total_spent': float(
            db.session.query(func.coalesce(func.sum(Booking.total_amount), 0))
            .filter_by(user_id=uid, payment_status='paid').scalar()
        ),
        'upcoming_trips': Booking.query.filter(
            Booking.user_id == uid,
            Booking.booking_status == 'confirmed',
            Booking.travel_date >= date.today()
        ).count(),
    }

    recent_bookings = (
        Booking.query.filter_by(user_id=uid)
        .order_by(Booking.booking_date.desc()).limit(10).all()
    )
    upcoming = (
        Booking.query.filter(
            Booking.user_id == uid,
            Booking.booking_status == 'confirmed',
            Booking.travel_date >= date.today()
        ).order_by(Booking.travel_date.asc()).limit(5).all()
    )

    # Attach route/bus for templates
    for b in recent_bookings + upcoming:
        b._route = BusRoute.query.get(b.route_id)
        b._bus = Bus.query.get(b.bus_id)

    return render_template('user/dashboard.html', stats=stats,
                           recent_bookings=recent_bookings, upcoming=upcoming)


@user_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        current_user.full_name = request.form.get('full_name', '').strip()
        current_user.phone = request.form.get('phone', '').strip()
        current_user.address = request.form.get('address', '').strip()
        db.session.commit()
        flash('Profile updated successfully.', 'success')
        return redirect(url_for('user.profile'))
    return render_template('user/profile.html')
