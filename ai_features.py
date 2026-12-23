"""
AI Bus Recommendation + Smart Price Prediction
- Suggests best buses based on price, timing, past bookings
- Predicts if price will go up or down
- Personalized homepage routes
"""
from flask import Blueprint, jsonify, request, render_template
from flask_login import current_user
from app import db
from app.models import Bus, BusRoute, Booking, User
from sqlalchemy import func
from datetime import datetime, date, timedelta

ai_bp = Blueprint('ai', __name__)


# ── AI Bus Recommendation ──────────────────────────────────────────────────────

def _score_route(route, travel_date_str, user_id=None):
    """Score a route 0-100 based on multiple factors."""
    score = 50
    fare = float(route.fare)

    # 1. Price score — cheaper = higher score
    avg_fare = db.session.query(func.avg(BusRoute.fare)).filter(
        BusRoute.from_city == route.from_city,
        BusRoute.to_city == route.to_city
    ).scalar() or fare
    if fare < avg_fare * 0.85:
        score += 20   # much cheaper than average
    elif fare < avg_fare:
        score += 10   # slightly cheaper
    elif fare > avg_fare * 1.15:
        score -= 15   # expensive

    # 2. Rating score
    if route.bus:
        rating = route.bus.rating or 4.0
        score += (rating - 3.0) * 10   # 4.5 rating → +15 pts

    # 3. Timing score — morning/evening preferred
    dep_hour = route.departure_time.hour if route.departure_time else 8
    if 6 <= dep_hour <= 10:
        score += 15   # morning preferred
    elif 18 <= dep_hour <= 21:
        score += 10   # evening preferred
    elif 0 <= dep_hour <= 4:
        score -= 10   # late night less preferred

    # 4. Past booking preference (if user logged in)
    if user_id:
        past = Booking.query.filter_by(
            user_id=user_id,
            bus_id=route.bus_id
        ).count()
        score += min(past * 5, 15)   # max +15 for repeat bookings

    # 5. Seat availability
    if route.bus:
        avail = route.bus.available_seats
        total = route.bus.total_seats
        fill_pct = (total - avail) / total * 100 if total > 0 else 0
        if fill_pct > 80:
            score -= 10   # almost full
        elif fill_pct < 30:
            score += 5    # plenty of seats

    return min(100, max(0, round(score)))


def _get_recommendation_label(score, fare, avg_fare):
    """Generate a human-readable recommendation label."""
    if score >= 80:
        return '🏆 Best Choice', 'success'
    elif score >= 65:
        return '👍 Recommended', 'primary'
    elif fare < avg_fare * 0.85:
        return '💰 Best Price', 'warning'
    else:
        return '', ''


@ai_bp.route('/recommend')
def recommend():
    """Return AI-scored bus recommendations for a route."""
    from_city = request.args.get('from', '').strip()
    to_city = request.args.get('to', '').strip()
    travel_date = request.args.get('date', date.today().isoformat())
    user_id = current_user.id if current_user.is_authenticated else None

    if not from_city or not to_city:
        return jsonify({'error': 'from and to required'}), 400

    routes = (
        BusRoute.query.join(Bus)
        .filter(
            BusRoute.from_city.ilike(f'%{from_city}%'),
            BusRoute.to_city.ilike(f'%{to_city}%'),
            Bus.status == 'active'
        )
        .order_by(BusRoute.fare.asc())
        .limit(20).all()
    )

    avg_fare = db.session.query(func.avg(BusRoute.fare)).filter(
        BusRoute.from_city.ilike(f'%{from_city}%'),
        BusRoute.to_city.ilike(f'%{to_city}%')
    ).scalar() or 500

    results = []
    for route in routes:
        score = _score_route(route, travel_date, user_id)
        label, badge = _get_recommendation_label(score, float(route.fare), float(avg_fare))
        results.append({
            'route_id': route.id,
            'bus_id': route.bus_id,
            'bus_name': route.bus.bus_name if route.bus else '',
            'bus_type': route.bus.bus_type if route.bus else '',
            'departure': str(route.departure_time),
            'arrival': str(route.arrival_time),
            'duration': route.duration,
            'fare': float(route.fare),
            'rating': route.bus.rating if route.bus else 4.0,
            'seats_left': route.bus.available_seats if route.bus else 0,
            'amenities': route.bus.amenities if route.bus else '',
            'ai_score': score,
            'label': label,
            'badge': badge,
        })

    # Sort by AI score
    results.sort(key=lambda x: x['ai_score'], reverse=True)
    return jsonify({'recommendations': results, 'avg_fare': float(avg_fare)})


# ── Smart Price Prediction ─────────────────────────────────────────────────────

@ai_bp.route('/price-prediction')
def price_prediction():
    """Predict if price will go up or down. Suggest book now or wait."""
    from_city = request.args.get('from', '').strip()
    to_city = request.args.get('to', '').strip()
    travel_date_str = request.args.get('date', '')

    try:
        travel_date = datetime.strptime(travel_date_str, '%Y-%m-%d').date()
    except ValueError:
        travel_date = date.today() + timedelta(days=3)

    days_ahead = (travel_date - date.today()).days

    # Get current avg fare
    avg_fare = db.session.query(func.avg(BusRoute.fare)).filter(
        BusRoute.from_city.ilike(f'%{from_city}%'),
        BusRoute.to_city.ilike(f'%{to_city}%')
    ).scalar() or 500
    avg_fare = float(avg_fare)

    # Prediction logic based on days ahead and day of week
    travel_weekday = travel_date.weekday()  # 0=Mon, 6=Sun
    is_weekend = travel_weekday >= 4  # Fri/Sat/Sun
    is_holiday_season = travel_date.month in [10, 11, 12, 1]  # Oct-Jan peak

    prediction = {}

    if days_ahead <= 1:
        prediction = {
            'action': 'book_now',
            'urgency': 'high',
            'message': '⚠️ Last minute! Prices are at peak. Book immediately.',
            'price_trend': 'rising',
            'confidence': 92,
            'expected_change': '+15-25%',
            'color': 'danger'
        }
    elif days_ahead <= 3:
        prediction = {
            'action': 'book_now',
            'urgency': 'high',
            'message': '🔥 Prices rising fast! Book in next 24 hours.',
            'price_trend': 'rising',
            'confidence': 85,
            'expected_change': '+10-20%',
            'color': 'warning'
        }
    elif is_weekend and days_ahead <= 7:
        prediction = {
            'action': 'book_now',
            'urgency': 'medium',
            'message': '📈 Weekend travel — prices will increase. Book today.',
            'price_trend': 'rising',
            'confidence': 78,
            'expected_change': '+8-15%',
            'color': 'warning'
        }
    elif is_holiday_season and days_ahead <= 14:
        prediction = {
            'action': 'book_now',
            'urgency': 'medium',
            'message': '🎉 Holiday season! Seats filling fast. Book now.',
            'price_trend': 'rising',
            'confidence': 80,
            'expected_change': '+10-20%',
            'color': 'warning'
        }
    elif days_ahead >= 14:
        prediction = {
            'action': 'wait',
            'urgency': 'low',
            'message': '✅ Good time to book! Prices are stable. Early bird discount available.',
            'price_trend': 'stable',
            'confidence': 72,
            'expected_change': '-5 to +5%',
            'color': 'success'
        }
    else:
        prediction = {
            'action': 'book_now',
            'urgency': 'medium',
            'message': '💡 Prices are fair now. Booking today is a good choice.',
            'price_trend': 'stable',
            'confidence': 68,
            'expected_change': '+5-10%',
            'color': 'info'
        }

    prediction['current_avg_fare'] = avg_fare
    prediction['days_ahead'] = days_ahead
    prediction['is_weekend'] = is_weekend
    return jsonify(prediction)


# ── Personalized Homepage Routes ───────────────────────────────────────────────

@ai_bp.route('/personalized-routes')
def personalized_routes():
    """Return personalized route suggestions for logged-in user."""
    if not current_user.is_authenticated:
        return jsonify({'routes': [], 'type': 'popular'})

    # Get user's most booked routes
    user_routes = (
        db.session.query(
            BusRoute.from_city,
            BusRoute.to_city,
            func.count(Booking.id).label('count'),
            func.min(BusRoute.fare).label('min_fare')
        )
        .join(Booking, Booking.route_id == BusRoute.id)
        .filter(Booking.user_id == current_user.id)
        .group_by(BusRoute.from_city, BusRoute.to_city)
        .order_by(func.count(Booking.id).desc())
        .limit(4).all()
    )

    if user_routes:
        return jsonify({
            'routes': [{'from': r.from_city, 'to': r.to_city,
                        'count': r.count, 'min_fare': float(r.min_fare)}
                       for r in user_routes],
            'type': 'personalized',
            'message': f'Based on your {sum(r.count for r in user_routes)} past trips'
        })

    # Fallback to popular routes
    popular = (
        db.session.query(
            BusRoute.from_city, BusRoute.to_city,
            func.count(Booking.id).label('count'),
            func.min(BusRoute.fare).label('min_fare')
        )
        .join(Booking, Booking.route_id == BusRoute.id)
        .group_by(BusRoute.from_city, BusRoute.to_city)
        .order_by(func.count(Booking.id).desc())
        .limit(4).all()
    )
    return jsonify({
        'routes': [{'from': r.from_city, 'to': r.to_city,
                    'count': r.count, 'min_fare': float(r.min_fare)}
                   for r in popular],
        'type': 'popular',
        'message': 'Popular routes'
    })


# ── Best Seat Suggestion ───────────────────────────────────────────────────────

@ai_bp.route('/best-seat/<int:bus_id>')
def best_seat(bus_id):
    """Suggest best seats based on type preference."""
    preference = request.args.get('preference', 'comfort')  # comfort/window/budget
    bus = Bus.query.get_or_404(bus_id)
    total = bus.total_seats

    from app.models import SeatAvailability
    travel_date = request.args.get('date', date.today().isoformat())
    booked = {s.seat_number for s in SeatAvailability.query.filter_by(
        bus_id=bus_id, travel_date=travel_date, is_available=False
    ).all()}

    suggestions = []

    if bus.bus_type == 'seater':
        # 2+2 layout — window seats are 1,2 per row (left side) and 3,4 (right side)
        for row in range(total // 4 + 1):
            base = row * 4
            window_seats = [str(base + 1), str(base + 4)]  # window seats
            aisle_seats  = [str(base + 2), str(base + 3)]  # aisle seats

            for s in window_seats:
                if s not in booked and int(s) <= total:
                    suggestions.append({'seat': s, 'type': 'window', 'icon': '🪟',
                                        'reason': 'Window seat — great view'})
            for s in aisle_seats:
                if s not in booked and int(s) <= total:
                    suggestions.append({'seat': s, 'type': 'aisle', 'icon': '💺',
                                        'reason': 'Aisle seat — easy access'})
    else:
        # Sleeper — lower berths preferred
        for i in range(1, total + 1, 3):
            lower = str(i)
            upper = str(i + 1)
            if lower not in booked and i <= total:
                suggestions.append({'seat': lower, 'type': 'lower', 'icon': '🛏️',
                                     'reason': 'Lower berth — comfortable, easy boarding'})
            if upper not in booked and i + 1 <= total:
                suggestions.append({'seat': upper, 'type': 'upper', 'icon': '🪜',
                                     'reason': 'Upper berth — more privacy'})

    # Filter by preference
    if preference == 'window':
        top = [s for s in suggestions if s['type'] in ('window', 'lower')][:3]
    elif preference == 'comfort':
        top = [s for s in suggestions if s['type'] in ('lower', 'aisle')][:3]
    else:
        top = suggestions[:3]

    return jsonify({
        'suggestions': top,
        'preference': preference,
        'bus_type': bus.bus_type
    })
