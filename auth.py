import random
import secrets
from datetime import datetime, timedelta
from flask import Blueprint, render_template, redirect, url_for, flash, request, session
from flask_login import login_user, logout_user, login_required, current_user
from app import db
from app.models import User, OTPRecord

auth_bp = Blueprint('auth', __name__)


# ── helpers ────────────────────────────────────────────────────────────────────

def _generate_otp() -> str:
    return str(random.randint(100000, 999999))


def _send_otp_whatsapp(phone: str, otp: str):
    try:
        from app.services.whatsapp import send_otp
        send_otp(phone, otp)
    except Exception:
        pass  # Never block OTP flow


# ── Password login ─────────────────────────────────────────────────────────────

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('admin.dashboard') if current_user.is_admin else url_for('user.dashboard'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        user = User.query.filter_by(email=email, status='active').first()
        if user and user.check_password(password):
            user.last_login = datetime.utcnow()
            user.login_count = (user.login_count or 0) + 1
            db.session.commit()
            login_user(user)
            next_page = request.args.get('next')
            return redirect(next_page or (url_for('admin.dashboard') if user.is_admin else url_for('user.dashboard')))
        flash('Invalid email or password.', 'danger')

    return render_template('auth/login.html')


# ── OTP login — step 1: enter phone ───────────────────────────────────────────

@auth_bp.route('/otp-login', methods=['GET', 'POST'])
def otp_login():
    if current_user.is_authenticated:
        return redirect(url_for('user.dashboard'))

    if request.method == 'POST':
        phone = request.form.get('phone', '').strip()
        # Normalise
        phone = phone.replace(' ', '').replace('-', '').lstrip('+')
        if phone.startswith('0'):
            phone = '91' + phone[1:]
        if len(phone) == 10:
            phone = '91' + phone

        user = User.query.filter(
            (User.phone == phone) | (User.phone == '+' + phone)
        ).filter_by(status='active').first()

        if not user:
            flash('No account found with this phone number. Please register first.', 'danger')
            return render_template('auth/otp_login.html')

        # Invalidate old OTPs
        OTPRecord.query.filter_by(phone=phone, purpose='login', is_used=False).update({'is_used': True})
        db.session.commit()

        otp = _generate_otp()
        record = OTPRecord(
            phone=phone,
            otp=otp,
            purpose='login',
            expires_at=datetime.utcnow() + timedelta(minutes=10)
        )
        db.session.add(record)
        db.session.commit()

        _send_otp_whatsapp(phone, otp)

        # Store phone in session for step 2
        session['otp_phone'] = phone
        session['otp_user_id'] = user.id

        flash(f'OTP sent to WhatsApp number ending in ...{phone[-4:]}', 'success')
        return redirect(url_for('auth.otp_verify'))

    return render_template('auth/otp_login.html')


# ── OTP login — step 2: verify OTP ────────────────────────────────────────────

@auth_bp.route('/otp-verify', methods=['GET', 'POST'])
def otp_verify():
    if current_user.is_authenticated:
        return redirect(url_for('user.dashboard'))

    phone = session.get('otp_phone')
    user_id = session.get('otp_user_id')

    if not phone or not user_id:
        flash('Session expired. Please try again.', 'warning')
        return redirect(url_for('auth.otp_login'))

    if request.method == 'POST':
        entered = request.form.get('otp', '').strip()
        record = OTPRecord.query.filter_by(
            phone=phone, otp=entered, purpose='login', is_used=False
        ).order_by(OTPRecord.created_at.desc()).first()

        if record and record.is_valid():
            record.is_used = True
            user = User.query.get(user_id)
            user.last_login = datetime.utcnow()
            user.login_count = (user.login_count or 0) + 1
            db.session.commit()
            session.pop('otp_phone', None)
            session.pop('otp_user_id', None)
            login_user(user)
            flash('Login successful!', 'success')
            return redirect(url_for('admin.dashboard') if user.is_admin else url_for('user.dashboard'))
        else:
            flash('Invalid or expired OTP. Please try again.', 'danger')

    return render_template('auth/otp_verify.html', phone=phone)


# ── Resend OTP ─────────────────────────────────────────────────────────────────

@auth_bp.route('/otp-resend', methods=['POST'])
def otp_resend():
    phone = session.get('otp_phone')
    user_id = session.get('otp_user_id')
    if not phone or not user_id:
        return redirect(url_for('auth.otp_login'))

    OTPRecord.query.filter_by(phone=phone, purpose='login', is_used=False).update({'is_used': True})
    otp = _generate_otp()
    db.session.add(OTPRecord(
        phone=phone, otp=otp, purpose='login',
        expires_at=datetime.utcnow() + timedelta(minutes=10)
    ))
    db.session.commit()
    _send_otp_whatsapp(phone, otp)
    flash('New OTP sent to your WhatsApp.', 'success')
    return redirect(url_for('auth.otp_verify'))


# ── Register ───────────────────────────────────────────────────────────────────

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))

    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        email = request.form.get('email', '').strip()
        username = request.form.get('username', '').strip()
        phone = request.form.get('phone', '').strip()
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')

        if password != confirm:
            flash('Passwords do not match.', 'danger')
        elif User.query.filter_by(email=email).first():
            flash('Email already registered.', 'danger')
        elif User.query.filter_by(username=username).first():
            flash('Username already taken.', 'danger')
        else:
            user = User(full_name=full_name, email=email, username=username, phone=phone)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            flash('Registration successful. Please log in.', 'success')
            return redirect(url_for('auth.login'))

    return render_template('auth/register.html')


# ── Logout ─────────────────────────────────────────────────────────────────────

@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('main.index'))


# ── Forgot / Reset password ────────────────────────────────────────────────────

@auth_bp.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        user = User.query.filter_by(email=email).first()
        if user:
            token = secrets.token_hex(32)
            user.reset_token = token
            user.reset_token_expiry = datetime.utcnow() + timedelta(hours=1)
            db.session.commit()
            flash('Password reset link sent to your email.', 'success')
        else:
            flash('No account found with that email.', 'danger')
    return render_template('auth/forgot_password.html')


@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    user = User.query.filter_by(reset_token=token).first()
    if not user or (user.reset_token_expiry and user.reset_token_expiry < datetime.utcnow()):
        flash('Invalid or expired reset link.', 'danger')
        return redirect(url_for('auth.forgot_password'))

    if request.method == 'POST':
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')
        if password != confirm:
            flash('Passwords do not match.', 'danger')
        else:
            user.set_password(password)
            user.reset_token = None
            user.reset_token_expiry = None
            db.session.commit()
            flash('Password reset successful. Please log in.', 'success')
            return redirect(url_for('auth.login'))

    return render_template('auth/reset_password.html', token=token)
