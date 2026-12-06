import math
from functools import wraps

from flask import abort, flash, redirect, render_template, request, url_for
from eapp import app, dao, db, login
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
            apartment.maCH for apartment in dao.layCanHoTrong()
        }
        try:
            max_tenants = dao.laySoNguoiToiDa()
        except ValueError as error:
            booking_rule_error = str(error)

    return render_template(
        'index.html',
        apartments=dao.layDanhSachCanHo(kw=keyword, page=page),
        keyword=keyword or '',
        page=page,
        pages=max(math.ceil(dao.demSoCanHo(kw=keyword) / page_size), 1),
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

    account = dao.xacThucTaiKhoan(username=username, password=password)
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
    elif dao.tenDangNhapDaTonTai(username):
        err_msg = 'Tên đăng nhập đã tồn tại.'
    else:
        dao.taoKhachHang(name, phone, username, password)
        return redirect('/login')

    return render_template('register.html', err_msg=err_msg)


@app.route('/customer/bookings/check', methods=['post'])
@customer_required
def check_booking_view():
    try:
        rental_request = dao.guiYeuCauThue(
            current_user.maTK,
            request.form.get('maCH', ''),
            request.form.get('soNguoi', '')
        )
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash(f'Đã gửi yêu cầu thuê căn hộ {rental_request.maCH}.', 'success')
    return redirect(url_for('index'))


@app.route('/owner/employees', methods=['get'])
@owner_required
def employees_view():
    return render_template('owner/employees.html', employees=dao.layDanhSachNhanVien())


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
    elif dao.tenDangNhapDaTonTai(username):
        flash('Tên đăng nhập đã tồn tại.', 'error')
    else:
        dao.taoNhanVien(name, phone, username, password)
        flash('Đã tạo tài khoản nhân viên.', 'success')

    return redirect(url_for('employees_view'))


@app.route('/owner/employees/<employee_id>/delete', methods=['post'])
@owner_required
def delete_employee_view(employee_id):
    try:
        dao.xoaNhanVien(employee_id)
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
        apartments=dao.layDanhSachCanHoQuanLy()
    )


@app.route('/owner/apartments', methods=['post'])
@owner_required
def create_apartment_view():
    try:
        apartment = dao.taoCanHo(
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
    apartment = dao.timCanHo(ma_ch)
    if apartment is None:
        abort(404)
    return render_template('owner/apartment_edit.html', apartment=apartment)


@app.route('/owner/apartments/<ma_ch>/edit', methods=['post'])
@owner_required
def update_apartment_view(ma_ch):
    try:
        apartment = dao.capNhatCanHo(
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
        dao.xoaCanHo(ma_ch)
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash(f'Đã xóa căn hộ {ma_ch}.', 'success')
    return redirect(url_for('apartments_view'))


@app.route(
    '/employee/contracts',
    methods=['get'],
    endpoint='employee_contracts_view'
)
@employee_required
def nhapThongTin():
    rule_error = None
    try:
        max_tenants = dao.laySoNguoiToiDa()
    except ValueError as error:
        max_tenants = None
        rule_error = str(error)

    return render_template(
        'employee/contracts.html',
        apartments=dao.layCanHoTrong(),
        customers=dao.layDanhSachKhachHang(),
        contracts=dao.layDanhSachHopDong(),
        rental_requests=dao.layDanhSachYeuCauThue(),
        max_tenants=max_tenants,
        rule_error=rule_error
    )


def hienThiKetQua(message=None, error=None, endpoint='employee_receipts_view'):
    if error is not None:
        flash(str(error), 'error')
    elif message is not None:
        flash(message, 'success')
    else:
        raise ValueError('Cần có thông báo thành công hoặc lỗi để hiển thị.')
    return redirect(url_for(endpoint))


@app.route(
    '/employee/contracts',
    methods=['post'],
    endpoint='create_contract_view'
)
@employee_required
def themHopDong():
    try:
        contract = dao.themHopDong(
            employee_account_id=current_user.maTK,
            apartment_id=request.form.get('maCH', ''),
            tenant_ids=request.form.getlist('maKH'),
            start_date=request.form.get('ngayBatDau', ''),
            duration_months=request.form.get('thoiHanThang', ''),
            rent=request.form.get('giaThue', ''),
            deposit=request.form.get('tienCoc', '')
        )
    except ValueError as error:
        return hienThiKetQua(error=error, endpoint='employee_contracts_view')
    return hienThiKetQua(
        message=f'Đã lập hợp đồng {contract.maHD}.',
        endpoint='employee_contracts_view'
    )


@app.route(
    '/employee/rental-requests/<request_id>/accept',
    methods=['post'],
    endpoint='accept_rental_request_view'
)
@employee_required
def tiepNhanYeuCau(request_id):
    try:
        contract = dao.tiepNhanYeuCauThue(
            request_id=request_id,
            employee_account_id=current_user.maTK,
            start_date=request.form.get('ngayBatDau', ''),
            duration_months=request.form.get('thoiHanThang', ''),
            rent=request.form.get('giaThue', ''),
            deposit=request.form.get('tienCoc', '')
        )
    except ValueError as error:
        return hienThiKetQua(error=error, endpoint='employee_contracts_view')
    return hienThiKetQua(
        message=f'Đã tiếp nhận yêu cầu và lập hợp đồng {contract.maHD}.',
        endpoint='employee_contracts_view'
    )


@app.route(
    '/employee/rental-requests/<request_id>/reject',
    methods=['post'],
    endpoint='reject_rental_request_view'
)
@employee_required
def tuChoiYeuCau(request_id):
    try:
        dao.tuChoiYeuCauThue(request_id)
    except ValueError as error:
        return hienThiKetQua(error=error, endpoint='employee_contracts_view')
    return hienThiKetQua(
        message='Đã từ chối yêu cầu thuê.',
        endpoint='employee_contracts_view'
    )


@app.route(
    '/employee/receipts',
    methods=['get'],
    endpoint='employee_receipts_view'
)
@employee_required
def chonPhieuThu():
    try:
        receipts = dao.BoDieuKhienXacNhanThanhToan().layThongTin(current_user.maTK)
    except ValueError as error:
        flash(str(error), 'error')
        receipts = []

    fee_types = dao.layDanhSachLoaiPhi()
    fee_prices = {}
    fee_price_errors = {}
    for fee in fee_types:
        try:
            fee_prices[fee.maLoaiPhi] = dao.layDonGiaLoaiPhi(fee)
        except ValueError as error:
            fee_price_errors[fee.maLoaiPhi] = str(error)

    return render_template(
        'employee/receipts.html',
        contracts=dao.layDanhSachHopDong(),
        fee_types=fee_types,
        fee_prices=fee_prices,
        fee_price_errors=fee_price_errors,
        receipts=receipts
    )


@app.route(
    '/employee/receipts',
    methods=['post'],
    endpoint='create_receipt_view'
)
@employee_required
def nhapChiSo():
    quantities = {
        fee.maLoaiPhi: request.form.get(f'quantity_{fee.maLoaiPhi}', '0')
        for fee in dao.layDanhSachLoaiPhi()
    }
    try:
        receipt = dao.lapPhieuThu(
            employee_account_id=current_user.maTK,
            contract_id=request.form.get('maHD', ''),
            billing_period=request.form.get('kyThu', ''),
            quantities=quantities
        )
    except ValueError as error:
        return hienThiKetQua(error=error, endpoint='employee_receipts_view')
    return hienThiKetQua(
        message=f'Đã lập phiếu thu {receipt.maPhieuThu}.',
        endpoint='employee_receipts_view'
    )


@app.route(
    '/employee/receipts/<receipt_id>/confirm',
    methods=['post'],
    endpoint='confirm_receipt_payment_view'
)
@employee_required
def xacNhanClick(receipt_id):
    try:
        receipt = dao.BoDieuKhienXacNhanThanhToan().xacNhanThanhToan(
            current_user.maTK, receipt_id
        )
    except ValueError as error:
        return hienThiKetQua(error=error, endpoint='employee_receipts_view')
    return hienThiKetQua(
        message=f'Đã xác nhận thanh toán phiếu thu {receipt.maPhieuThu}.',
        endpoint='employee_receipts_view'
    )


@app.route(
    '/customer/receipts',
    methods=['get'],
    endpoint='customer_receipts_view'
)
@customer_required
def chonTraCuu():
    try:
        receipts = dao.layDanhSach(current_user.maTK)
    except ValueError as error:
        flash(str(error), 'error')
        receipts = []
    return render_template('customer/receipts.html', receipts=receipts)


@app.route(
    '/customer/receipts/<receipt_id>/pay',
    methods=['post'],
    endpoint='request_receipt_payment_view'
)
@customer_required
def thanhToanClick(receipt_id):
    try:
        receipt = dao.thanhToan(current_user.maTK, receipt_id)
    except ValueError as error:
        return hienThiKetQua(
            error=error,
            endpoint='customer_receipts_view'
        )
    return hienThiKetQua(
        message=(
            f'Đã gửi yêu cầu thanh toán phiếu {receipt.maPhieuThu}; '
            'vui lòng chờ nhân viên xác nhận.'
        ),
        endpoint='customer_receipts_view'
    )


@app.route(
    '/customer/contracts',
    methods=['get'],
    endpoint='customer_contracts_view'
)
@customer_required
def xemHopDong():
    try:
        contracts = dao.layHopDongCuaKhachHang(current_user.maTK)
        rental_requests = dao.layYeuCauThueCuaKhachHang(current_user.maTK)
    except ValueError as error:
        flash(str(error), 'error')
        contracts = []
        rental_requests = []
    return render_template(
        'customer/contracts.html',
        contracts=contracts,
        rental_requests=rental_requests
    )


@login.user_loader
def get_user(account_id):
    return dao.timTaiKhoan(account_id)


if __name__ == '__main__':
    with app.app_context():
        from eapp import admin
        db.create_all()
        app.run(debug=True)
