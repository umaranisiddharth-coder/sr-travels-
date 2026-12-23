from flask import Blueprint, request, jsonify, redirect, url_for, flash, render_template
from flask_login import login_required, current_user
from functools import wraps
from app import db
from app.models import PromoCode
from datetime import datetime

promo_bp = Blueprint('promo', __name__)


def admin_required(f):
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if not current_user.is_admin:
            return jsonify({'error': 'Admin required'}), 403
        return f(*args, **kwargs)
    return decorated


@promo_bp.route('/validate', methods=['POST'])
@login_required
def validate():
    code = request.json.get('code', '').strip().upper()
    amount = request.json.get('amount', 0)

    promo = PromoCode.query.filter_by(code=code).first()
    if not promo:
        return jsonify({'valid': False, 'message': 'Invalid promo code'})

    valid, msg = promo.is_valid()
    if not valid:
        return jsonify({'valid': False, 'message': msg})

    if amount < promo.min_amount:
        return jsonify({'valid': False, 'message': f'Minimum order ₹{promo.min_amount} required'})

    discount = promo.apply(amount)
    return jsonify({
        'valid': True,
        'discount': discount,
        'final': round(amount - discount, 2),
        'message': f'Promo applied! You save ₹{discount:.2f}'
    })


# Admin: manage promo codes
@promo_bp.route('/admin/list')
@admin_required
def admin_list():
    promos = PromoCode.query.order_by(PromoCode.created_at.desc()).all()
    return render_template('admin/promos.html', promos=promos)


@promo_bp.route('/admin/add', methods=['GET', 'POST'])
@admin_required
def admin_add():
    if request.method == 'POST':
        from datetime import datetime
        valid_until = request.form.get('valid_until')
        promo = PromoCode(
            code=request.form['code'].strip().upper(),
            discount_type=request.form['discount_type'],
            discount_value=float(request.form['discount_value']),
            min_amount=float(request.form.get('min_amount') or 0),
            max_uses=int(request.form.get('max_uses') or 100),
            valid_until=datetime.strptime(valid_until, '%Y-%m-%d') if valid_until else None,
        )
        db.session.add(promo)
        db.session.commit()
        flash(f'Promo code {promo.code} created.', 'success')
        return redirect(url_for('promo.admin_list'))
    return render_template('admin/add_promo.html')


@promo_bp.route('/admin/toggle/<int:promo_id>', methods=['POST'])
@admin_required
def toggle(promo_id):
    promo = PromoCode.query.get_or_404(promo_id)
    promo.is_active = not promo.is_active
    db.session.commit()
    flash(f'Promo {promo.code} {"activated" if promo.is_active else "deactivated"}.', 'success')
    return redirect(url_for('promo.admin_list'))
