"""Admin CSV export for bookings and revenue."""
import csv
import io
from flask import Blueprint, Response, request
from flask_login import login_required, current_user
from functools import wraps
from app.models import Booking, BusRoute, Bus, User
from app import db
from sqlalchemy import func
from datetime import datetime, timedelta

export_bp = Blueprint('export', __name__)


def admin_required(f):
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if not current_user.is_admin:
            from flask import abort
            abort(403)
        return f(*args, **kwargs)
    return decorated


@export_bp.route('/bookings.csv')
@admin_required
def bookings_csv():
    days = request.args.get('days', 30, type=int)
    since = datetime.utcnow() - timedelta(days=days)
    bookings = Booking.query.filter(Booking.booking_date >= since)\
        .order_by(Booking.booking_date.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Booking ID', 'User', 'Email', 'Route', 'Travel Date',
                     'Seats', 'Amount', 'Booking Status', 'Payment Status',
                     'Payment Method', 'Booking Date'])

    for b in bookings:
        user = User.query.get(b.user_id)
        route = BusRoute.query.get(b.route_id)
        writer.writerow([
            b.booking_id,
            user.full_name if user else '',
            user.email if user else '',
            f"{route.from_city} → {route.to_city}" if route else '',
            b.travel_date,
            b.seats_booked,
            b.total_amount,
            b.booking_status,
            b.payment_status,
            b.payment_method or '',
            b.booking_date.strftime('%Y-%m-%d %H:%M'),
        ])

    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename=bookings_{days}days.csv'}
    )


@export_bp.route('/revenue.csv')
@admin_required
def revenue_csv():
    monthly = (
        db.session.query(
            func.date_format(Booking.booking_date, '%Y-%m').label('month'),
            func.count(Booking.id).label('bookings'),
            func.sum(Booking.total_amount).label('revenue'),
        )
        .filter(Booking.payment_status == 'paid')
        .group_by('month').order_by('month').all()
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Month', 'Bookings', 'Revenue (INR)'])
    for row in monthly:
        writer.writerow([row.month, row.bookings, float(row.revenue or 0)])

    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=revenue_report.csv'}
    )

