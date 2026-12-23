from flask import Blueprint, render_template, abort
from flask_login import login_required, current_user
from app.models import Booking

ticket_bp = Blueprint('ticket', __name__)


@ticket_bp.route('/download/<int:booking_id>')
@login_required
def download(booking_id):
    booking = Booking.query.filter_by(id=booking_id, user_id=current_user.id).first_or_404()
    if booking.payment_status != 'paid':
        abort(403)
    return render_template('ticket/ticket.html', booking=booking)
