"""
WhatsApp messaging — completely optional.
If WHATSAPP_ACCESS_TOKEN is not set, messages are silently skipped (no errors).
"""
import requests
from flask import current_app


def _normalise_phone(phone: str) -> str:
    phone = phone.strip().lstrip('+').replace(' ', '').replace('-', '')
    if phone.startswith('0'):
        phone = '91' + phone[1:]
    if len(phone) == 10:
        phone = '91' + phone
    return phone


def _send(phone: str, message: str) -> bool:
    token = current_app.config.get('WHATSAPP_ACCESS_TOKEN', '').strip()
    phone_id = current_app.config.get('WHATSAPP_PHONE_NUMBER_ID', '').strip()

    # Skip silently if not configured
    if not token or not phone_id or token == 'your_whatsapp_token':
        current_app.logger.debug(f"[WhatsApp SKIP — not configured] To: {phone}")
        return False

    phone = _normalise_phone(phone)
    url = f"https://graph.facebook.com/v18.0/{phone_id}/messages"
    headers = {
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }
    payload = {
        'messaging_product': 'whatsapp',
        'to': phone,
        'type': 'text',
        'text': {'body': message}
    }
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=8)
        if resp.status_code == 200:
            return True
        current_app.logger.warning(f"WhatsApp API {resp.status_code}: {resp.text[:200]}")
        return False
    except Exception as e:
        current_app.logger.warning(f"WhatsApp send skipped: {e}")
        return False


def send_otp(phone: str, otp: str) -> bool:
    if not phone:
        return False
    msg = (
        f"🚌 *SR Travels* — Your OTP\n\n"
        f"Your login OTP is: *{otp}*\n"
        f"Valid for 10 minutes. Do not share with anyone.\n\n"
        f"_SR Travels — India's Trusted Bus Booking_"
    )
    return _send(phone, msg)


def send_ticket(phone: str, booking, route, bus) -> bool:
    if not phone:
        return False
    msg = (
        f"🎫 *SR Travels — Booking Confirmed!*\n\n"
        f"📋 Booking ID: *{booking.booking_id}*\n"
        f"🚌 Bus: {bus.bus_name if bus else 'N/A'}\n"
        f"📍 Route: {route.from_city} → {route.to_city}\n"
        f"🕐 Departure: {route.departure_time}\n"
        f"📅 Travel Date: {booking.travel_date}\n"
        f"💺 Seats: {booking.seats_booked}\n"
        f"💰 Amount Paid: ₹{booking.total_amount}\n\n"
        f"✅ Status: *CONFIRMED*\n\n"
        f"Have a safe journey! 🙏\n"
        f"_SR Travels_"
    )
    return _send(phone, msg)


def send_payment_bill(phone: str, booking, route, bus) -> bool:
    if not phone:
        return False
    base = round(float(booking.total_amount) / 1.05, 2)
    gst = round(base * 0.05, 2)
    convenience = 30.0
    total = round(base + gst + convenience, 2)
    msg = (
        f"🧾 *SR Travels — Payment Receipt*\n\n"
        f"Booking ID: *{booking.booking_id}*\n"
        f"Route: {route.from_city} → {route.to_city}\n"
        f"Date: {booking.travel_date}\n"
        f"Seats: {booking.seats_booked}\n\n"
        f"Base Fare:       ₹{base:.2f}\n"
        f"GST (5%):        ₹{gst:.2f}\n"
        f"Convenience Fee: ₹{convenience:.2f}\n"
        f"*Total Paid:     ₹{total:.2f}*\n\n"
        f"Payment via: {booking.payment_method or 'Online'}\n"
        f"Thank you for choosing SR Travels! 🚌"
    )
    return _send(phone, msg)
