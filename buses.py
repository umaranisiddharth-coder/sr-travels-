from flask import Blueprint, render_template, request, jsonify
from app.models import Bus, BusRoute, SeatAvailability
from app import db
from datetime import date
from sqlalchemy import func

buses_bp = Blueprint('buses', __name__)

POPULAR_CITIES = [
    # Maharashtra
    'Mumbai', 'Pune', 'Nagpur', 'Nashik', 'Aurangabad', 'Solapur', 'Kolhapur',
    'Sangli', 'Satara', 'Ratnagiri', 'Sindhudurg', 'Thane', 'Raigad', 'Palghar',
    'Ahmednagar', 'Dhule', 'Jalgaon', 'Nandurbar', 'Beed', 'Latur', 'Osmanabad',
    'Nanded', 'Hingoli', 'Parbhani', 'Jalna', 'Buldhana', 'Akola', 'Washim',
    'Amravati', 'Yavatmal', 'Wardha', 'Chandrapur', 'Gadchiroli', 'Gondia',
    'Bhandara', 'Miraj',
    # Other major cities
    'Delhi', 'Bangalore', 'Chennai', 'Hyderabad', 'Jaipur', 'Kolkata',
    'Ahmedabad', 'Goa', 'Agra', 'Varanasi', 'Kochi', 'Amritsar',
    'Shimla', 'Manali', 'Rishikesh', 'Udaipur', 'Jodhpur', 'Mysore',
    'Chandigarh', 'Lucknow', 'Indore', 'Bhopal', 'Patna',
]


@buses_bp.route('/search')
def search():
    from_city  = request.args.get('from', '').strip()
    to_city    = request.args.get('to', '').strip()
    travel_date = request.args.get('date', date.today().isoformat())
    bus_type   = request.args.get('bus_type', '')
    amenity    = request.args.get('amenity', '')
    min_fare   = request.args.get('min_fare', type=float)
    max_fare   = request.args.get('max_fare', type=float)
    dep_time   = request.args.get('dep_time', '')   # morning/afternoon/evening/night
    sort_by    = request.args.get('sort', 'fare')
    page       = request.args.get('page', 1, type=int)
    per_page   = 10

    routes = []
    total  = 0

    if from_city and to_city:
        query = (
            BusRoute.query
            .join(Bus)
            .filter(
                BusRoute.from_city.ilike(f'%{from_city}%'),
                BusRoute.to_city.ilike(f'%{to_city}%'),
                Bus.status == 'active'
            )
        )
        if bus_type:
            query = query.filter(Bus.bus_type == bus_type)
        if amenity:
            query = query.filter(Bus.amenities.ilike(f'%{amenity}%'))
        if min_fare:
            query = query.filter(BusRoute.fare >= min_fare)
        if max_fare:
            query = query.filter(BusRoute.fare <= max_fare)
        if dep_time:
            time_ranges = {
                'morning':   ('05:00', '11:59'),
                'afternoon': ('12:00', '16:59'),
                'evening':   ('17:00', '20:59'),
                'night':     ('21:00', '23:59'),
            }
            if dep_time in time_ranges:
                t1, t2 = time_ranges[dep_time]
                query = query.filter(
                    func.time(BusRoute.departure_time).between(t1, t2)
                )
        if sort_by == 'rating':
            query = query.order_by(Bus.rating.desc())
        elif sort_by == 'duration':
            query = query.order_by(BusRoute.duration.asc())
        else:
            query = query.order_by(BusRoute.fare.asc())

        total = query.count()
        routes = query.offset((page - 1) * per_page).limit(per_page).all()

    total_pages = (total + per_page - 1) // per_page

    return render_template(
        'buses/search.html',
        routes=routes, from_city=from_city, to_city=to_city,
        travel_date=travel_date, popular_cities=POPULAR_CITIES,
        bus_type=bus_type, amenity=amenity, sort_by=sort_by,
        dep_time=dep_time, page=page, total_pages=total_pages, total=total,
        min_fare=min_fare, max_fare=max_fare,
    )


@buses_bp.route('/cities')
def cities():
    """Autocomplete endpoint — returns matching city names."""
    q = request.args.get('q', '').strip()
    if len(q) < 2:
        return jsonify([])
    results = (
        db.session.query(BusRoute.from_city)
        .filter(BusRoute.from_city.ilike(f'%{q}%'))
        .distinct()
        .limit(10)
        .all()
    )
    cities_list = sorted(set([r[0] for r in results]))
    return jsonify(cities_list)


@buses_bp.route('/<int:bus_id>/details')
def bus_details(bus_id):
    bus = Bus.query.get_or_404(bus_id)
    from app.models import BusReview
    reviews = BusReview.query.filter_by(bus_id=bus_id)\
        .order_by(BusReview.created_at.desc()).limit(5).all()
    return jsonify({
        'id': bus.id, 'bus_name': bus.bus_name,
        'bus_number': bus.bus_number, 'bus_type': bus.bus_type,
        'total_seats': bus.total_seats, 'amenities': bus.amenities,
        'rating': bus.rating, 'total_reviews': bus.total_reviews,
        'reviews': [{'rating': r.rating, 'comment': r.comment,
                     'user': r.reviewer.full_name if r.reviewer else 'User'}
                    for r in reviews]
    })


@buses_bp.route('/seats/<int:bus_id>')
def seat_availability(bus_id):
    travel_date = request.args.get('date', date.today().isoformat())
    route_id = request.args.get('route_id', type=int)
    bus = Bus.query.get_or_404(bus_id)

    booked_seats_raw = SeatAvailability.query.filter_by(
        bus_id=bus_id, travel_date=travel_date, is_available=False
    ).all()
    booked_seats = [s.seat_number for s in booked_seats_raw]

    # Get gender per seat from passengers table
    from app.models import Passenger, Booking as BookingModel
    seat_genders = {}
    male_count = 0
    female_count = 0
    for sa in booked_seats_raw:
        if sa.booking_id:
            pax = Passenger.query.filter_by(
                booking_id=sa.booking_id,
                seat_number=sa.seat_number
            ).first()
            if pax and pax.gender:
                seat_genders[sa.seat_number] = pax.gender
                if pax.gender == 'male':
                    male_count += 1
                elif pax.gender == 'female':
                    female_count += 1

    from app.models import BusRoute
    route = BusRoute.query.get(route_id) if route_id else (bus.routes[0] if bus.routes else None)

    return render_template(
        'buses/seat_selection.html',
        bus=bus, route=route, travel_date=travel_date,
        booked_seats=booked_seats,
        seat_genders=seat_genders,
        male_count=male_count,
        female_count=female_count,
    )
