import os
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from functools import wraps
from sqlalchemy import func
from app import db
from app.models import Bus, BusRoute, Booking, User, Payment, BusTracking
from app.utils import save_upload, delete_upload
from datetime import datetime, timedelta, date

admin_bp = Blueprint('admin', __name__)


def admin_required(f):
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if not current_user.is_admin:
            flash('Admin access required.', 'danger')
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return decorated


# ── Dashboard ──────────────────────────────────────────────────────────────────

@admin_bp.route('/')
@admin_required
def dashboard():
    from sqlalchemy import text
    stats = {
        'total_bookings':  Booking.query.count(),
        'today_bookings':  Booking.query.filter(func.date(Booking.booking_date) == date.today()).count(),
        'total_revenue':   float(db.session.query(func.coalesce(func.sum(Booking.total_amount), 0)).filter_by(payment_status='paid').scalar()),
        'today_revenue':   float(db.session.query(func.coalesce(func.sum(Booking.total_amount), 0)).filter(Booking.payment_status == 'paid', func.date(Booking.booking_date) == date.today()).scalar()),
        'total_users':     User.query.filter_by(user_type='user').count(),
        'total_buses':     Bus.query.filter_by(status='active').count(),
        'total_routes':    BusRoute.query.count(),
        'total_cities':    int(db.session.execute(text('SELECT COUNT(DISTINCT from_city) FROM bus_routes')).scalar() or 0),
        'pending_bookings': Booking.query.filter_by(booking_status='pending').count(),
        'failed_payments': Booking.query.filter_by(payment_status='failed').count(),
    }

    recent_bookings = Booking.query.order_by(Booking.booking_date.desc()).limit(10).all()
    for b in recent_bookings:
        b._route = BusRoute.query.get(b.route_id)
        b._user  = User.query.get(b.user_id)

    monthly_raw = (
        db.session.query(
            func.date_format(Booking.booking_date, '%b %Y').label('month'),
            func.coalesce(func.sum(Booking.total_amount), 0).label('revenue'),
            func.count(Booking.id).label('bookings')
        )
        .filter(Booking.payment_status == 'paid',
                Booking.booking_date >= datetime.now() - timedelta(days=365))
        .group_by(func.date_format(Booking.booking_date, '%Y-%m'))
        .order_by(func.date_format(Booking.booking_date, '%Y-%m'))
        .all()
    )
    monthly_labels   = [r.month for r in monthly_raw]
    monthly_revenues = [float(r.revenue) for r in monthly_raw]
    monthly_bookings = [int(r.bookings) for r in monthly_raw]

    now_str = datetime.now().strftime('%d %b %Y, %I:%M %p')

    return render_template(
        'admin/dashboard.html',
        stats=stats,
        recent_bookings=recent_bookings,
        monthly_labels=monthly_labels,
        monthly_revenues=monthly_revenues,
        monthly_bookings=monthly_bookings,
        now=now_str,
    )


# ── Buses ──────────────────────────────────────────────────────────────────────

@admin_bp.route('/buses')
@admin_required
def buses():
    q = request.args.get('q', '').strip()
    status = request.args.get('status', '')
    query = Bus.query
    if q:
        query = query.filter(Bus.bus_name.ilike(f'%{q}%') | Bus.bus_number.ilike(f'%{q}%'))
    if status:
        query = query.filter_by(status=status)
    page = request.args.get('page', 1, type=int)
    buses = query.order_by(Bus.created_at.desc()).paginate(page=page, per_page=20, error_out=False)
    return render_template('admin/buses.html', buses=buses, q=q, status=status)


@admin_bp.route('/buses/add', methods=['GET', 'POST'])
@admin_required
def add_bus():
    if request.method == 'POST':
        image_file = request.files.get('image')
        image_name = save_upload(image_file, 'buses')
        bus = Bus(
            bus_number=request.form['bus_number'].strip(),
            bus_name=request.form['bus_name'].strip(),
            operator_name=request.form.get('operator_name', '').strip(),
            bus_type=request.form['bus_type'],
            total_seats=int(request.form['total_seats']),
            available_seats=int(request.form['total_seats']),
            amenities=request.form.get('amenities', '').strip(),
            facilities=request.form.get('facilities', '').strip(),
            rating=float(request.form.get('rating') or 4.5),
            image=image_name,
            status=request.form.get('status', 'active'),
        )
        db.session.add(bus)
        db.session.commit()
        flash(f'Bus {bus.bus_name} added successfully.', 'success')
        return redirect(url_for('admin.buses'))
    return render_template('admin/add_bus.html')


@admin_bp.route('/buses/edit/<int:bus_id>', methods=['GET', 'POST'])
@admin_required
def edit_bus(bus_id):
    bus = Bus.query.get_or_404(bus_id)
    if request.method == 'POST':
        bus.bus_name = request.form['bus_name'].strip()
        bus.operator_name = request.form.get('operator_name', '').strip()
        bus.bus_type = request.form['bus_type']
        bus.total_seats = int(request.form['total_seats'])
        bus.amenities = request.form.get('amenities', '').strip()
        bus.facilities = request.form.get('facilities', '').strip()
        bus.rating = float(request.form.get('rating') or bus.rating)
        bus.status = request.form.get('status', 'active')
        image_file = request.files.get('image')
        if image_file and image_file.filename:
            delete_upload(bus.image, 'buses')
            bus.image = save_upload(image_file, 'buses')
        else:
            image_url_input = request.form.get('image_url_input', '').strip()
            if image_url_input:
                bus.image = image_url_input
        db.session.commit()
        flash('Bus updated.', 'success')
        return redirect(url_for('admin.buses'))
    return render_template('admin/edit_bus.html', bus=bus)


@admin_bp.route('/buses/delete/<int:bus_id>', methods=['POST'])
@admin_required
def delete_bus(bus_id):
    bus = Bus.query.get_or_404(bus_id)
    active = Booking.query.filter_by(bus_id=bus_id, booking_status='confirmed').count()
    if active:
        flash('Cannot delete bus with active bookings.', 'danger')
    else:
        delete_upload(bus.image, 'buses')
        db.session.delete(bus)
        db.session.commit()
        flash('Bus deleted.', 'success')
    return redirect(url_for('admin.buses'))


# ── Routes ─────────────────────────────────────────────────────────────────────

@admin_bp.route('/routes')
@admin_required
def routes():
    q = request.args.get('q', '').strip()
    query = BusRoute.query
    if q:
        query = query.filter(BusRoute.from_city.ilike(f'%{q}%') | BusRoute.to_city.ilike(f'%{q}%'))
    page = request.args.get('page', 1, type=int)
    all_routes = query.order_by(BusRoute.created_at.desc()).paginate(page=page, per_page=25, error_out=False)
    return render_template('admin/routes.html', routes=all_routes, q=q)


@admin_bp.route('/routes/add', methods=['GET', 'POST'])
@admin_required
def add_route():
    buses = Bus.query.filter_by(status='active').order_by(Bus.bus_name).all()
    if request.method == 'POST':
        route = BusRoute(
            bus_id=int(request.form['bus_id']),
            from_city=request.form['from_city'].strip(),
            to_city=request.form['to_city'].strip(),
            departure_time=request.form['departure_time'],
            arrival_time=request.form['arrival_time'],
            duration=request.form.get('duration', '').strip(),
            fare=float(request.form['fare']),
            frequency=request.form.get('frequency', 'Daily').strip(),
            boarding_points=request.form.get('boarding_points', '').strip(),
            dropping_points=request.form.get('dropping_points', '').strip(),
        )
        db.session.add(route)
        db.session.commit()
        flash(f'Route {route.from_city} → {route.to_city} added.', 'success')
        return redirect(url_for('admin.routes'))
    return render_template('admin/add_route.html', buses=buses)


@admin_bp.route('/routes/edit/<int:route_id>', methods=['GET', 'POST'])
@admin_required
def edit_route(route_id):
    route = BusRoute.query.get_or_404(route_id)
    buses = Bus.query.filter_by(status='active').order_by(Bus.bus_name).all()
    if request.method == 'POST':
        route.bus_id = int(request.form['bus_id'])
        route.from_city = request.form['from_city'].strip()
        route.to_city = request.form['to_city'].strip()
        route.departure_time = request.form['departure_time']
        route.arrival_time = request.form['arrival_time']
        route.duration = request.form.get('duration', '').strip()
        route.fare = float(request.form['fare'])
        route.frequency = request.form.get('frequency', 'Daily').strip()
        route.boarding_points = request.form.get('boarding_points', '').strip()
        route.dropping_points = request.form.get('dropping_points', '').strip()
        db.session.commit()
        flash('Route updated.', 'success')
        return redirect(url_for('admin.routes'))
    return render_template('admin/edit_route.html', route=route, buses=buses)


@admin_bp.route('/routes/delete/<int:route_id>', methods=['POST'])
@admin_required
def delete_route(route_id):
    route = BusRoute.query.get_or_404(route_id)
    active = Booking.query.filter_by(route_id=route_id, booking_status='confirmed').count()
    if active:
        flash('Cannot delete route with active bookings.', 'danger')
    else:
        db.session.delete(route)
        db.session.commit()
        flash('Route deleted.', 'success')
    return redirect(url_for('admin.routes'))


# ── Bookings ───────────────────────────────────────────────────────────────────

@admin_bp.route('/bookings')
@admin_required
def bookings():
    status = request.args.get('status')
    query = Booking.query
    if status:
        query = query.filter_by(booking_status=status)
    page = request.args.get('page', 1, type=int)
    all_bookings = query.order_by(Booking.booking_date.desc()).paginate(page=page, per_page=25, error_out=False)
    for b in all_bookings.items:
        b._route = BusRoute.query.get(b.route_id)
        b._user = User.query.get(b.user_id)
    return render_template('admin/bookings.html', bookings=all_bookings)


# ── Users ──────────────────────────────────────────────────────────────────────

@admin_bp.route('/users')
@admin_required
def users():
    q = request.args.get('q', '').strip()
    query = User.query
    if q:
        query = query.filter(User.full_name.ilike(f'%{q}%') | User.email.ilike(f'%{q}%'))
    page = request.args.get('page', 1, type=int)
    all_users = query.order_by(User.created_at.desc()).paginate(page=page, per_page=25, error_out=False)
    return render_template('admin/users.html', users=all_users, q=q)


# ── Tracking ───────────────────────────────────────────────────────────────────

@admin_bp.route('/tracking/update', methods=['POST'])
@admin_required
def update_tracking():
    data = request.get_json(force=True)
    bus_id = data.get('bus_id')
    tracking = BusTracking.query.filter_by(bus_id=bus_id).first()
    if not tracking:
        tracking = BusTracking(bus_id=bus_id)
        db.session.add(tracking)
    tracking.current_latitude = data.get('latitude')
    tracking.current_longitude = data.get('longitude')
    tracking.current_location = data.get('location')
    tracking.speed = data.get('speed', 0)
    tracking.status = data.get('status', 'moving')
    tracking.last_updated = datetime.utcnow()
    db.session.commit()
    return jsonify({'success': True})


# ── Reports ────────────────────────────────────────────────────────────────────

@admin_bp.route('/reports')
@admin_required
def reports():
    monthly = (
        db.session.query(
            func.date_format(Booking.booking_date, '%b %Y').label('month'),
            func.coalesce(func.sum(Booking.total_amount), 0).label('revenue'),
            func.count(Booking.id).label('bookings')
        )
        .filter(Booking.payment_status == 'paid', Booking.booking_date >= datetime.now() - timedelta(days=365))
        .group_by(func.date_format(Booking.booking_date, '%Y-%m'))
        .order_by(func.date_format(Booking.booking_date, '%Y-%m')).all()
    )
    top_routes = (
        db.session.query(BusRoute.from_city, BusRoute.to_city,
                         func.count(Booking.id).label('bookings'),
                         func.coalesce(func.sum(Booking.total_amount), 0).label('revenue'))
        .join(Booking, Booking.route_id == BusRoute.id).filter(Booking.payment_status == 'paid')
        .group_by(BusRoute.id).order_by(func.count(Booking.id).desc()).limit(10).all()
    )
    top_buses = (
        db.session.query(Bus.bus_name, Bus.bus_number,
                         func.count(Booking.id).label('bookings'),
                         func.coalesce(func.sum(Booking.total_seats), 0).label('seats_sold'))
        .join(Booking, Booking.bus_id == Bus.id).filter(Booking.payment_status == 'paid')
        .group_by(Bus.id).order_by(func.count(Booking.id).desc()).limit(10).all()
    )
    total_revenue = float(db.session.query(func.coalesce(func.sum(Booking.total_amount), 0)).filter_by(payment_status='paid').scalar())
    return render_template('admin/reports.html', monthly=monthly, top_routes=top_routes,
                           top_buses=top_buses, total_revenue=total_revenue)

