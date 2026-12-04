import math
from functools import wraps

from flask import abort, flash, redirect, render_template, request, url_for
from eapp import app, dao, login
from flask_login import current_user, login_user, logout_user


def owner_required(view):
    @wraps(view)
    def decorated_view(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('login_view', next=request.path))
        if not current_user.is_owner:
            abort(403)
        return view(*args, **kwargs)

    return decorated_view


def employee_required(view):
    @wraps(view)
    def decorated_view(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('login_view', next=request.path))
        if not current_user.is_employee:
            abort(403)
        return view(*args, **kwargs)

    return decorated_view


def customer_required(view):
    @wraps(view)
    def decorated_view(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('login_view', next=request.path))
        if not current_user.is_customer:
            abort(403)
        return view(*args, **kwargs)

    return decorated_view


@app.route('/')
def index():
    keyword = request.args.get('kw')
    try:
        page = max(int(request.args.get('page', 1)), 1)
    except ValueError:
        abort(400, description='Trang phải là số nguyên dương.')

    page_size = app.config['PAGE_SIZE']
    is_customer = current_user.is_authenticated and current_user.is_customer
    available_apartment_ids = set()
    max_tenants = None
    booking_rule_error = None
    if is_customer:
        available_apartment_ids = {
            apartment.maCH for apartment in dao.get_available_apartments()
        }
        try:
            max_tenants = dao.get_max_tenants()
        except ValueError as error:
            booking_rule_error = str(error)

    return render_template(
        'index.html',
        apartments=dao.load_apartments(kw=keyword, page=page),
        keyword=keyword or '',
        page=page,
        pages=max(math.ceil(dao.count_apartments(kw=keyword) / page_size), 1),
        is_customer=is_customer,
        available_apartment_ids=available_apartment_ids,
        max_tenants=max_tenants,
        booking_rule_error=booking_rule_error
    )


@app.route('/login')
def login_view():
    return render_template('login.html')


@app.route('/login', methods=['post'])
def login_process():
    username = request.form.get('username', '')
    password = request.form.get('password', '')

    account = dao.authenticate(username=username, password=password)
    if not account or not account.is_active or not account.has_supported_role:
        flash('Thông tin đăng nhập không hợp lệ hoặc tài khoản đã bị khóa.', 'error')
        return redirect(url_for('login_view'))

    login_user(account)
    next_page = request.args.get('next')
    if next_page and next_page.startswith('/') and not next_page.startswith('//'):
        if account.is_owner or not next_page.startswith(('/admin', '/owner/')):
            return redirect(next_page)

    return redirect('/admin' if account.is_owner else '/')


@app.route('/logout')
def logout_process():
    logout_user()
    return redirect('/login')


@app.route('/register')
def register_view():
    return render_template('register.html')


@app.route('/register', methods=['post'])
def register_process():
    name = request.form.get('name', '').strip()
    phone = request.form.get('phone', '').strip()
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')
    confirm = request.form.get('confirm', '')

    err_msg = None
    if not name or not username or not password or password != confirm:
        err_msg = 'Vui lòng nhập đầy đủ thông tin và xác nhận đúng mật khẩu.'
    elif dao.username_exists(username):
        err_msg = 'Tên đăng nhập đã tồn tại.'
    else:
        dao.create_customer(name, phone, username, password)
        return redirect('/login')

    return render_template('register.html', err_msg=err_msg)


@app.route('/customer/bookings/check', methods=['post'])
@customer_required
def check_booking_view():
    try:
        apartment = dao.validate_booking_selection(
            request.form.get('maCH', ''),
            request.form.get('soNguoi', '')
        )
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash(
            f'Căn hộ {apartment.maCH} còn trống và số người hợp lệ. '
            'Theo lựa chọn giữ nguyên cơ sở dữ liệu, yêu cầu chưa được lưu; '
            'vui lòng liên hệ nhân viên để tiếp tục.',
            'success'
        )
    return redirect(url_for('index'))


@app.route('/owner/employees', methods=['get'])
@owner_required
def employees_view():
    return render_template('owner/employees.html', employees=dao.load_employees())


@app.route('/owner/employees', methods=['post'])
@owner_required
def create_employee_view():
    name = request.form.get('name', '').strip()
    phone = request.form.get('phone', '').strip()
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')
    confirm = request.form.get('confirm', '')

    if not name or not username or not password or password != confirm:
        flash('Vui lòng nhập đầy đủ thông tin và xác nhận đúng mật khẩu.', 'error')
    elif dao.username_exists(username):
        flash('Tên đăng nhập đã tồn tại.', 'error')
    else:
        dao.create_employee(name, phone, username, password)
        flash('Đã tạo tài khoản nhân viên.', 'success')

    return redirect(url_for('employees_view'))


@app.route('/owner/employees/<employee_id>/delete', methods=['post'])
@owner_required
def delete_employee_view(employee_id):
    try:
        dao.delete_employee(employee_id)
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash('Đã xóa nhân viên và tài khoản đăng nhập.', 'success')
    return redirect(url_for('employees_view'))


@app.route('/owner/apartments', methods=['get'])
@owner_required
def apartments_view():
    return render_template(
        'owner/apartments.html',
        apartments=dao.load_apartments_for_management()
    )


@app.route('/owner/apartments', methods=['post'])
@owner_required
def create_apartment_view():
    try:
        apartment = dao.create_apartment(
            ma_ch=request.form.get('maCH', ''),
            area=request.form.get('dienTich', ''),
            room_type=request.form.get('loaiPhong', ''),
            status=request.form.get('tinhTrang', '')
        )
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash(f'Đã thêm căn hộ {apartment.maCH}.', 'success')
    return redirect(url_for('apartments_view'))


@app.route('/owner/apartments/<ma_ch>/edit', methods=['get'])
@owner_required
def edit_apartment_view(ma_ch):
    apartment = dao.get_apartment(ma_ch)
    if apartment is None:
        abort(404)
    return render_template('owner/apartment_edit.html', apartment=apartment)


@app.route('/owner/apartments/<ma_ch>/edit', methods=['post'])
@owner_required
def update_apartment_view(ma_ch):
    try:
        apartment = dao.update_apartment(
            ma_ch=ma_ch,
            area=request.form.get('dienTich', ''),
            room_type=request.form.get('loaiPhong', ''),
            status=request.form.get('tinhTrang', '')
        )
    except ValueError as error:
        flash(str(error), 'error')
        return redirect(url_for('edit_apartment_view', ma_ch=ma_ch))

    flash(f'Đã cập nhật căn hộ {apartment.maCH}.', 'success')
    return redirect(url_for('apartments_view'))


@app.route('/owner/apartments/<ma_ch>/delete', methods=['post'])
@owner_required
def delete_apartment_view(ma_ch):
    try:
        dao.delete_apartment(ma_ch)
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash(f'Đã xóa căn hộ {ma_ch}.', 'success')
    return redirect(url_for('apartments_view'))


@app.route('/employee/contracts', methods=['get'])
@employee_required
def employee_contracts_view():
    rule_error = None
    try:
        max_tenants = dao.get_max_tenants()
    except ValueError as error:
        max_tenants = None
        rule_error = str(error)

    return render_template(
        'employee/contracts.html',
        apartments=dao.get_available_apartments(),
        customers=dao.load_customers(),
        contracts=dao.load_contracts(),
        max_tenants=max_tenants,
        rule_error=rule_error
    )


@app.route('/employee/contracts', methods=['post'])
@employee_required
def create_contract_view():
    try:
        contract = dao.create_contract(
            employee_account_id=current_user.maTK,
            apartment_id=request.form.get('maCH', ''),
            tenant_ids=request.form.getlist('maKH'),
            start_date=request.form.get('ngayBatDau', ''),
            duration_months=request.form.get('thoiHanThang', ''),
            rent=request.form.get('giaThue', ''),
            deposit=request.form.get('tienCoc', '')
        )
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash(f'Đã lập hợp đồng {contract.maHD}.', 'success')
    return redirect(url_for('employee_contracts_view'))


@app.route('/employee/receipts', methods=['get'])
@employee_required
def employee_receipts_view():
    return render_template(
        'employee/receipts.html',
        contracts=dao.load_contracts(),
        fee_types=dao.load_fee_types(),
        receipts=dao.load_receipts()
    )


@app.route('/employee/receipts', methods=['post'])
@employee_required
def create_receipt_view():
    quantities = {
        fee.maLoaiPhi: request.form.get(f'quantity_{fee.maLoaiPhi}', '0')
        for fee in dao.load_fee_types()
    }
    try:
        receipt = dao.create_receipt(
            employee_account_id=current_user.maTK,
            contract_id=request.form.get('maHD', ''),
            billing_period=request.form.get('kyThu', ''),
            quantities=quantities
        )
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash(f'Đã lập phiếu thu {receipt.maPhieuThu}.', 'success')
    return redirect(url_for('employee_receipts_view'))


@app.route('/employee/receipts/<receipt_id>/confirm', methods=['post'])
@employee_required
def confirm_receipt_payment_view(receipt_id):
    try:
        receipt = dao.confirm_receipt_payment(current_user.maTK, receipt_id)
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash(f'Đã xác nhận thanh toán phiếu thu {receipt.maPhieuThu}.', 'success')
    return redirect(url_for('employee_receipts_view'))


@app.route('/customer/receipts', methods=['get'])
@customer_required
def customer_receipts_view():
    try:
        receipts = dao.load_customer_receipts(current_user.maTK)
    except ValueError as error:
        flash(str(error), 'error')
        receipts = []
    return render_template('customer/receipts.html', receipts=receipts)


@app.route('/customer/receipts/<receipt_id>/pay', methods=['post'])
@customer_required
def request_receipt_payment_view(receipt_id):
    try:
        receipt = dao.request_receipt_payment(current_user.maTK, receipt_id)
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash(
            f'Đã gửi yêu cầu thanh toán phiếu {receipt.maPhieuThu}; '
            'vui lòng chờ nhân viên xác nhận.',
            'success'
        )
    return redirect(url_for('customer_receipts_view'))


@login.user_loader
def get_user(account_id):
    return dao.get_account_by_id(account_id)


if __name__ == '__main__':
    with app.app_context():
        from eapp import admin
        app.run(debug=True)
