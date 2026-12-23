"""
All new features: Loyalty, Wishlist, Referral, Dynamic Pricing,
Insurance, Dark Mode, API endpoints, Tawk.to chat.
"""
import secrets
from flask import Blueprint, request, jsonify, redirect, url_for, flash, session
from flask_login import login_required, current_user
from app import db
from app.models import (LoyaltyPoints, SavedTrip, Referral,
                        InsuranceAddon, Booking, BusRoute, Bus)

features_bp = Blueprint('features', __name__)


# ── 1. Loyalty Points ──────────────────────────────────────────────────────────

@features_bp.route('/loyalty')
@login_required
def loyalty():
    rec = LoyaltyPoints.query.filter_by(user_id=current_user.id).first()
    return jsonify({
        'points': rec.points if rec else 0,
        'total_earned': rec.total_earned if rec else 0,
        'total_redeemed': rec.total_redeemed if rec else 0,
        'value': (rec.points if rec else 0) // 10,  # ₹1 per 10 points
    })


@features_bp.route('/loyalty/redeem', methods=['POST'])
@login_required
def redeem_points():
    points = request.json.get('points', 0)
    if points <= 0:
        return jsonify({'success': False, 'message': 'Invalid points'})
    if LoyaltyPoints.redeem(current_user.id, points):
        db.session.commit()
        discount = points // 10
        return jsonify({'success': True, 'discount': discount,
                        'message': f'Redeemed {points} points = ₹{discount} discount'})
    return jsonify({'success': False, 'message': 'Insufficient points'})


# ── 2. Saved Trips / Wishlist ──────────────────────────────────────────────────

@features_bp.route('/wishlist/save', methods=['POST'])
@login_required
def save_trip():
    from_city = request.json.get('from_city', '').strip()
    to_city = request.json.get('to_city', '').strip()
    if not from_city or not to_city:
        return jsonify({'success': False})
    existing = SavedTrip.query.filter_by(
        user_id=current_user.id, from_city=from_city, to_city=to_city
    ).first()
    if existing:
        return jsonify({'success': True, 'message': 'Already saved'})
    db.session.add(SavedTrip(user_id=current_user.id,
                             from_city=from_city, to_city=to_city))
    db.session.commit()
    return jsonify({'success': True, 'message': 'Trip saved!'})


@features_bp.route('/wishlist')
@login_required
def wishlist():
    trips = SavedTrip.query.filter_by(user_id=current_user.id)\
        .order_by(SavedTrip.created_at.desc()).all()
    return jsonify([{'id': t.id, 'from': t.from_city, 'to': t.to_city} for t in trips])


@features_bp.route('/wishlist/delete/<int:trip_id>', methods=['POST'])
@login_required
def delete_saved_trip(trip_id):
    trip = SavedTrip.query.filter_by(id=trip_id, user_id=current_user.id).first_or_404()
    db.session.delete(trip)
    db.session.commit()
    return jsonify({'success': True})


# ── 6. Referral Program ────────────────────────────────────────────────────────

@features_bp.route('/referral/code')
@login_required
def get_referral_code():
    ref = Referral.query.filter_by(referrer_id=current_user.id,
                                   referred_id=None).first()
    if not ref:
        code = f"SR{current_user.id}{secrets.token_hex(3).upper()}"
        ref = Referral(referrer_id=current_user.id, referral_code=code)
        db.session.add(ref)
        db.session.commit()
    count = Referral.query.filter_by(referrer_id=current_user.id)\
        .filter(Referral.referred_id.isnot(None)).count()
    return jsonify({
        'code': ref.referral_code,
        'link': f"{request.host_url}auth/register?ref={ref.referral_code}",
        'referrals': count,
        'earned': count * 50
    })


@features_bp.route('/referral/apply', methods=['POST'])
@login_required
def apply_referral():
    code = request.json.get('code', '').strip().upper()
    ref = Referral.query.filter_by(referral_code=code)\
        .filter(Referral.referred_id.is_(None)).first()
    if not ref:
        return jsonify({'success': False, 'message': 'Invalid or used referral code'})
    if ref.referrer_id == current_user.id:
        return jsonify({'success': False, 'message': 'Cannot use your own referral code'})
    ref.referred_id = current_user.id
    ref.reward_given = True
    # Give loyalty points to both
    LoyaltyPoints.earn(ref.referrer_id, 500)   # 500 pts = ₹50
    LoyaltyPoints.earn(current_user.id, 500)
    db.session.commit()
    return jsonify({'success': True, 'message': 'Referral applied! ₹50 credit added to both accounts.'})


# ── 8. Dynamic Pricing ─────────────────────────────────────────────────────────

def get_dynamic_fare(route_id, travel_date, base_fare):
    """Calculate dynamic fare based on seat availability and advance booking."""
    from datetime import datetime, date
    from app.models import SeatAvailability

    route = BusRoute.query.get(route_id)
    if not route:
        return float(base_fare), 0, ''

    bus = Bus.query.get(route.bus_id)
    if not bus:
        return float(base_fare), 0, ''

    booked = SeatAvailability.query.filter_by(
        bus_id=bus.id, travel_date=travel_date, is_available=False
    ).count()
    total = bus.total_seats
    fill_pct = (booked / total * 100) if total > 0 else 0

    fare = float(base_fare)
    label = ''

    # Early bird discount
    if isinstance(travel_date, str):
        td = datetime.strptime(travel_date, '%Y-%m-%d').date()
    else:
        td = travel_date
    days_ahead = (td - date.today()).days

    if days_ahead >= 7:
        fare = round(fare * 0.90, 2)
        label = '10% Early Bird'
    elif fill_pct >= 80:
        fare = round(fare * 1.20, 2)
        label = '20% Surge'
    elif fill_pct >= 60:
        fare = round(fare * 1.10, 2)
        label = '10% Surge'

    seats_left = total - booked
    return fare, seats_left, label


@features_bp.route('/dynamic-fare')
def dynamic_fare():
    route_id = request.args.get('route_id', type=int)
    travel_date = request.args.get('date', '')
    base_fare = request.args.get('base_fare', type=float, default=0)
    fare, seats_left, label = get_dynamic_fare(route_id, travel_date, base_fare)
    return jsonify({'fare': fare, 'seats_left': seats_left, 'label': label})


# ── 10. Insurance Add-on ───────────────────────────────────────────────────────

@features_bp.route('/insurance/add', methods=['POST'])
@login_required
def add_insurance():
    booking_id = request.json.get('booking_id')
    booking = Booking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    if not booking.insurance:
        db.session.add(InsuranceAddon(booking_id=booking_id))
        db.session.commit()
    return jsonify({'success': True, 'amount': 49, 'message': 'Travel insurance added (₹49)'})


# ── 15. REST API for Mobile App ────────────────────────────────────────────────

@features_bp.route('/api/routes')
def api_routes():
    from_city = request.args.get('from', '')
    to_city = request.args.get('to', '')
    travel_date = request.args.get('date', '')
    routes = BusRoute.query.join(Bus).filter(
        BusRoute.from_city.ilike(f'%{from_city}%'),
        BusRoute.to_city.ilike(f'%{to_city}%'),
        Bus.status == 'active'
    ).limit(20).all()
    return jsonify([{
        'route_id': r.id, 'bus_id': r.bus_id,
        'from': r.from_city, 'to': r.to_city,
        'departure': str(r.departure_time), 'arrival': str(r.arrival_time),
        'duration': r.duration, 'fare': float(r.fare),
        'bus_name': r.bus.bus_name, 'bus_type': r.bus.bus_type,
        'rating': r.bus.rating, 'seats_available': r.bus.available_seats,
        'amenities': r.bus.amenities,
    } for r in routes])


@features_bp.route('/api/booking/<int:booking_id>')
@login_required
def api_booking(booking_id):
    b = Booking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    return jsonify({
        'booking_id': b.booking_id, 'travel_date': str(b.travel_date),
        'seats': b.seats_booked, 'amount': float(b.total_amount),
        'status': b.booking_status, 'payment': b.payment_status,
    })
