from flask import Blueprint, render_template
from sqlalchemy import func
from app.models import Bus, BusRoute, Booking, User

main_bp = Blueprint('main', __name__)


@main_bp.route('/')
def index():
    popular_routes = (
        BusRoute.query
        .join(Bus)
        .filter(Bus.status == 'active')
        .with_entities(
            BusRoute.from_city,
            BusRoute.to_city,
            func.min(BusRoute.fare).label('min_fare'),
            func.count(BusRoute.id).label('bus_count'),
        )
        .group_by(BusRoute.from_city, BusRoute.to_city)
        .order_by(func.count(BusRoute.id).desc())
        .limit(8).all()
    )
    stats = {
        'total_users':    User.query.filter_by(user_type='user').count(),
        'total_buses':    Bus.query.filter_by(status='active').count(),
        'total_routes':   BusRoute.query.count(),
        'total_bookings': Booking.query.count(),
    }
    cities = sorted(set(
        [r.from_city for r in BusRoute.query.with_entities(BusRoute.from_city).distinct()] +
        [r.to_city   for r in BusRoute.query.with_entities(BusRoute.to_city).distinct()]
    ))
    return render_template('index.html', popular_routes=popular_routes, stats=stats, cities=cities)
