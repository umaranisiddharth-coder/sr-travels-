from flask import Blueprint, render_template, jsonify, request
from flask_login import current_user
from app.models import Bus, BusTracking, Booking, BusRoute
from app import db
from datetime import date

tracking_bp = Blueprint('tracking', __name__)


@tracking_bp.route('/')
def index():
    from flask import current_app
    gmaps_key = current_app.config.get('GOOGLE_MAPS_API_KEY', '')

    # Logged-in non-admin users → show only their booked buses
    if current_user.is_authenticated and not current_user.is_admin:
        bookings = Booking.query.filter(
            Booking.user_id == current_user.id,
            Booking.booking_status.in_(['confirmed', 'pending']),
            Booking.travel_date >= date.today()
        ).order_by(Booking.travel_date.asc()).all()

        user_buses = []
        seen = set()
        for b in bookings:
            if not b.bus_id or b.bus_id in seen:
                continue
            bus = Bus.query.get(b.bus_id)
            route = BusRoute.query.get(b.route_id)
            if bus:
                user_buses.append({
                    'booking': b,
                    'bus': bus,
                    'route': route,
                    'tracking': bus.tracking
                })
                seen.add(b.bus_id)

        return render_template('tracking/my_buses.html',
                               user_buses=user_buses,
                               gmaps_key=gmaps_key)

    # Admin or guest → show all buses
    buses = Bus.query.filter_by(status='active').all()
    return render_template('tracking/index.html', buses=buses, gmaps_key=gmaps_key)


@tracking_bp.route('/my-buses')
def my_buses_data():
    """JSON endpoint — tracking data for current user's booked buses only."""
    if not current_user.is_authenticated:
        return jsonify([])

    bookings = Booking.query.filter(
        Booking.user_id == current_user.id,
        Booking.booking_status.in_(['confirmed', 'pending']),
        Booking.travel_date >= date.today()
    ).all()

    result = []
    seen = set()
    for b in bookings:
        if not b.bus_id or b.bus_id in seen:
            continue
        bus = Bus.query.get(b.bus_id)
        route = BusRoute.query.get(b.route_id)
        if bus and bus.tracking:
            t = bus.tracking
            result.append({
                'bus_id': bus.id,
                'bus_name': bus.bus_name,
                'bus_number': bus.bus_number,
                'booking_id': b.booking_id,
                'from_city': route.from_city if route else '',
                'to_city': route.to_city if route else '',
                'travel_date': str(b.travel_date),
                'latitude': t.current_latitude,
                'longitude': t.current_longitude,
                'speed': t.speed or 0,
                'status': t.status or 'stopped',
                'location': t.current_location or '',
                'last_updated': t.last_updated.isoformat() if t.last_updated else None,
            })
            seen.add(b.bus_id)
    return jsonify(result)


@tracking_bp.route('/all')
def all_buses():
    """All active buses — for admin/guest view."""
    result = []
    for bus in Bus.query.filter_by(status='active').all():
        t = bus.tracking
        if t:
            result.append({
                'bus_id': bus.id,
                'bus_name': bus.bus_name,
                'bus_number': bus.bus_number,
                'latitude': t.current_latitude,
                'longitude': t.current_longitude,
                'speed': t.speed or 0,
                'status': t.status or 'stopped',
                'location': t.current_location or '',
                'last_updated': t.last_updated.isoformat() if t.last_updated else None,
            })
    return jsonify(result)


@tracking_bp.route('/bus/<int:bus_id>')
def bus_location(bus_id):
    bus = Bus.query.get_or_404(bus_id)
    t = bus.tracking
    if not t:
        return jsonify({'error': 'No tracking data'}), 404
    return jsonify({
        'bus_id': bus_id,
        'bus_name': bus.bus_name,
        'bus_number': bus.bus_number,
        'latitude': t.current_latitude,
        'longitude': t.current_longitude,
        'speed': t.speed or 0,
        'status': t.status or 'stopped',
        'location': t.current_location or '',
        'last_updated': t.last_updated.isoformat() if t.last_updated else None,
    })
