"""Send booking confirmation email with ticket details."""
from flask import current_app, render_template_string


def send_booking_email(booking, route, bus, user):
    """Send confirmation email. Silent if SMTP not configured."""
    if not current_app.config.get('MAIL_USERNAME'):
        current_app.logger.debug('[Email SKIP] SMTP not configured')
        return False
    try:
        from flask_mail import Message
        from app import mail

        subject = f'Booking Confirmed — {booking.booking_id} | SR Travels'
        html = render_template_string(EMAIL_TEMPLATE,
                                      booking=booking, route=route,
                                      bus=bus, user=user)
        msg = Message(subject=subject,
                      recipients=[user.email],
                      html=html,
                      sender='SR Travels <noreply@srtravels.com>')
        mail.send(msg)
        return True
    except Exception as e:
        current_app.logger.warning(f'Email send failed: {e}')
        return False


EMAIL_TEMPLATE = """
<!DOCTYPE html>
<html>
<head><meta charset="UTF-8"></head>
<body style="font-family:Arial,sans-serif;background:#f5f5f5;padding:20px;">
<div style="max-width:600px;margin:0 auto;background:#fff;border-radius:12px;overflow:hidden;">
  <div style="background:linear-gradient(135deg,#d32f2f,#b71c1c);color:#fff;padding:24px;text-align:center;">
    <h1 style="margin:0;font-size:1.8rem;">&#128652; SR Travels</h1>
    <p style="margin:8px 0 0;opacity:.85;">Booking Confirmed!</p>
  </div>
  <div style="padding:24px;">
    <p>Dear <strong>{{ user.full_name }}</strong>,</p>
    <p>Your bus ticket has been confirmed. Here are your booking details:</p>
    <table style="width:100%;border-collapse:collapse;margin:16px 0;">
      <tr style="background:#fff5f5;">
        <td style="padding:10px;border:1px solid #eee;font-weight:bold;">Booking ID</td>
        <td style="padding:10px;border:1px solid #eee;color:#d32f2f;font-weight:bold;">{{ booking.booking_id }}</td>
      </tr>
      {% if route %}
      <tr>
        <td style="padding:10px;border:1px solid #eee;font-weight:bold;">Route</td>
        <td style="padding:10px;border:1px solid #eee;">{{ route.from_city }} &#8594; {{ route.to_city }}</td>
      </tr>
      <tr style="background:#fff5f5;">
        <td style="padding:10px;border:1px solid #eee;font-weight:bold;">Departure</td>
        <td style="padding:10px;border:1px solid #eee;">{{ route.departure_time }}</td>
      </tr>
      {% endif %}
      {% if bus %}
      <tr>
        <td style="padding:10px;border:1px solid #eee;font-weight:bold;">Bus</td>
        <td style="padding:10px;border:1px solid #eee;">{{ bus.bus_name }}</td>
      </tr>
      {% endif %}
      <tr style="background:#fff5f5;">
        <td style="padding:10px;border:1px solid #eee;font-weight:bold;">Travel Date</td>
        <td style="padding:10px;border:1px solid #eee;">{{ booking.travel_date }}</td>
      </tr>
      <tr>
        <td style="padding:10px;border:1px solid #eee;font-weight:bold;">Seats</td>
        <td style="padding:10px;border:1px solid #eee;">{{ booking.seats_booked }}</td>
      </tr>
      <tr style="background:#fff5f5;">
        <td style="padding:10px;border:1px solid #eee;font-weight:bold;">Amount Paid</td>
        <td style="padding:10px;border:1px solid #eee;color:#2e7d32;font-weight:bold;">&#8377;{{ booking.total_amount }}</td>
      </tr>
    </table>
    <div style="background:#e8f5e9;border-radius:8px;padding:12px;margin:16px 0;font-size:.9rem;">
      &#9989; Please carry a valid photo ID. Board 15 minutes before departure.
    </div>
    <p style="color:#666;font-size:.85rem;">
      For support: info@srtravels.com | +91-9876543210<br>
      Payment via: razorpay.me/@srtoursandtravels8305
    </p>
  </div>
  <div style="background:#1a1a2e;color:#aaa;padding:16px;text-align:center;font-size:.8rem;">
    &#169; 2026 SR Travels. All rights reserved.
  </div>
</div>
</body>
</html>
"""
