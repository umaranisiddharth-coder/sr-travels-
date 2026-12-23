"""Bulk import buses and routes from CSV."""
import csv
import io
from flask import Blueprint, request, flash, redirect, url_for, render_template, Response
from flask_login import login_required, current_user
from functools import wraps
from app import db
from app.models import Bus, BusRoute
from datetime import time as dt_time

bulk_bp = Blueprint('bulk_import', __name__)


def admin_required(f):
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if not current_user.is_admin:
            from flask import abort
            abort(403)
        return f(*args, **kwargs)
    return decorated


@bulk_bp.route('/buses', methods=['GET', 'POST'])
@admin_required
def import_buses():
    if request.method == 'POST':
        f = request.files.get('csv_file')
        if not f:
            flash('No file uploaded.', 'danger')
            return redirect(url_for('bulk.import_buses'))
        stream = io.StringIO(f.stream.read().decode('utf-8'))
        reader = csv.DictReader(stream)
        added = skipped = 0
        for row in reader:
            try:
                if Bus.query.filter_by(bus_number=row['bus_number'].strip()).first():
                    skipped += 1
                    continue
                bus = Bus(
                    bus_number=row['bus_number'].strip(),
                    bus_name=row['bus_name'].strip(),
                    operator_name=row.get('operator_name', 'SR Travels').strip(),
                    bus_type=row.get('bus_type', 'seater').strip(),
                    total_seats=int(row.get('total_seats', 40)),
                    available_seats=int(row.get('total_seats', 40)),
                    amenities=row.get('amenities', 'AC, WiFi').strip(),
                    rating=float(row.get('rating', 4.5)),
                    status='active',
                )
                db.session.add(bus)
                added += 1
            except Exception:
                skipped += 1
        db.session.commit()
        flash(f'Import complete: {added} buses added, {skipped} skipped.', 'success')
        return redirect(url_for('admin.buses'))
    return render_template('admin/bulk_import.html')


@bulk_bp.route('/buses/template')
@admin_required
def bus_template():
    """Download CSV template for bus import."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['bus_number', 'bus_name', 'operator_name', 'bus_type',
                     'total_seats', 'amenities', 'rating'])
    writer.writerow(['SR-999', 'VRL Travels Volvo', 'VRL Travels', 'seater',
                     '40', 'AC, WiFi, USB Charging', '4.5'])
    output.seek(0)
    return Response(output.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': 'attachment; filename=bus_import_template.csv'})
