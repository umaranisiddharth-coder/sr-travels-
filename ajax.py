from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user
from app import db
from app.models import Booking

ajax_bp = Blueprint('ajax', __name__)


@ajax_bp.route('/booking-status')
@login_required
def booking_status():
    booking_id = request.args.get('booking_id', type=int)
    if not booking_id:
        return jsonify({'error': 'Invalid booking ID'}), 400
    booking = Booking.query.filter_by(id=booking_id, user_id=current_user.id).first()
    if not booking:
        return jsonify({'error': 'Booking not found'}), 404
    return jsonify({
        'status': booking.booking_status,
        'payment_status': booking.payment_status,
        'booking_status': booking.booking_status
    })


@ajax_bp.route('/cancel-booking', methods=['POST'])
@login_required
def cancel_booking():
    booking_id = request.json.get('booking_id')
    reason = request.json.get('reason', '')
    booking = Booking.query.filter_by(id=booking_id, user_id=current_user.id).first()
    if not booking:
        return jsonify({'success': False, 'message': 'Booking not found'})
    if booking.booking_status in ('confirmed', 'pending'):
        booking.booking_status = 'cancelled'
        db.session.commit()
        return jsonify({'success': True, 'message': 'Booking cancelled successfully.'})
    return jsonify({'success': False, 'message': 'Cannot cancel this booking.'})
