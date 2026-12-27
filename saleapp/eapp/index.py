import math
from datetime import date
from functools import wraps

from flask import abort, flash, redirect, render_template, request, url_for
from eapp import app, dao, db, login
from flask_login import current_user, login_user, logout_user


@app.context_processor
def them_so_thong_bao_vao_header():
    so_hoa_don_chua_thanh_toan = 0
    so_yeu_cau_thue_cho_duyet = 0
    so_phieu_thu_den_han = 0
    if (
        current_user.is_authenticated
        and current_user.la_khach_hang
        and current_user.khach_hang is not None
    ):
        so_hoa_don_chua_thanh_toan = dao.dem_hoa_don_chua_thanh_toan(
            current_user.maTK
        )
    if current_user.is_authenticated and current_user.la_nhan_vien:
        so_yeu_cau_thue_cho_duyet = len(dao.lay_danh_sach_yeu_cau_thue())
        so_phieu_thu_den_han = len(dao.lay_hop_dong_den_han_thu())
    return {
        'so_hoa_don_chua_thanh_toan': so_hoa_don_chua_thanh_toan,
        'so_yeu_cau_thue_cho_duyet': so_yeu_cau_thue_cho_duyet,
        'so_phieu_thu_den_han': so_phieu_thu_den_han
    }


def _phan_nhom_hop_dong(contracts):
    active_contracts = []
    expired_contracts = []
    other_contracts = []
    expired_statuses = {
        'hethan', 'daketthuc', 'expired', 'ended', 'terminated'
    }
    for contract in contracts:
        status = dao.chuan_hoa_gia_tri_tai_khoan(contract.trangThai)
        if status in dao.ACTIVE_CONTRACT_STATUSES:
            active_contracts.append(contract)
        elif status in expired_statuses:
            expired_contracts.append(contract)
        else:
            other_contracts.append(contract)
    return active_contracts, expired_contracts, other_contracts


def _phan_nhom_phieu_thu(receipts):
    receipt_groups = {
        dao.chuan_hoa_gia_tri_tai_khoan(status): []
        for status in (
            dao.UNPAID_RECEIPT_STATUS,
            dao.PAYMENT_PENDING_STATUS,
            dao.PAID_RECEIPT_STATUS
        )
    }
    other_receipts = []
    for receipt in receipts:
        status = dao.chuan_hoa_gia_tri_tai_khoan(receipt.trangThai)
        receipt_groups.get(status, other_receipts).append(receipt)

    return (
        receipt_groups[
            dao.chuan_hoa_gia_tri_tai_khoan(dao.UNPAID_RECEIPT_STATUS)
        ],
        receipt_groups[
            dao.chuan_hoa_gia_tri_tai_khoan(dao.PAYMENT_PENDING_STATUS)
        ],
        receipt_groups[
            dao.chuan_hoa_gia_tri_tai_khoan(dao.PAID_RECEIPT_STATUS)
        ],
        other_receipts
    )


def yeu_cau_chu(view):
    @wraps(view)
    def ham_boc(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('giao_dien_dang_nhap', next=request.path))
        if not current_user.la_chu_so_huu:
            abort(403)
        return view(*args, **kwargs)

    return ham_boc


def yeu_cau_nhan_vien(view):
    @wraps(view)
    def ham_boc(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('giao_dien_dang_nhap', next=request.path))
        if not current_user.la_nhan_vien:
            abort(403)
        return view(*args, **kwargs)

    return ham_boc


def yeu_cau_khach_hang(view):
    @wraps(view)
    def ham_boc(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('giao_dien_dang_nhap', next=request.path))
        if not current_user.la_khach_hang:
            abort(403)
        return view(*args, **kwargs)

    return ham_boc


@app.route('/')
def trang_chu():
    keyword = request.args.get('kw')
    try:
        page = max(int(request.args.get('page', 1)), 1)
    except ValueError:
        abort(400, description='Trang phải là số nguyên dương.')

    page_size = app.config['PAGE_SIZE']
    la_khach_hang = current_user.is_authenticated and current_user.la_khach_hang
    available_apartment_ids = set()
    if la_khach_hang:
        available_apartment_ids = {
            apartment.maCH for apartment in dao.lay_can_ho_trong()
        }

    return render_template(
        'index.html',
        apartments=dao.lay_danh_sach_can_ho(kw=keyword, page=page),
        keyword=keyword or '',
        page=page,
        pages=max(math.ceil(dao.dem_so_can_ho(kw=keyword) / page_size), 1),
        la_khach_hang=la_khach_hang,
        available_apartment_ids=available_apartment_ids
    )


@app.route('/login')
def giao_dien_dang_nhap():
    return render_template('login.html')


@app.route('/login', methods=['post'])
def xu_ly_dang_nhap():
    username = request.form.get('username', '')
    password = request.form.get('password', '')

    account = dao.xac_thuc_tai_khoan(username=username, password=password)
    if not account or not account.dang_hoat_dong or not account.co_vai_tro_duoc_ho_tro:
        flash('Thông tin đăng nhập không hợp lệ hoặc tài khoản đã bị khóa.', 'error')
        return redirect(url_for('giao_dien_dang_nhap'))

    login_user(account)
    next_page = request.args.get('next')
    if next_page and next_page.startswith('/') and not next_page.startswith('//'):
        if account.la_chu_so_huu or not next_page.startswith(('/admin', '/owner/')):
            return redirect(next_page)

    return redirect('/admin' if account.la_chu_so_huu else '/')


@app.route('/logout')
def xu_ly_dang_xuat():
    logout_user()
    return redirect('/login')


@app.route('/register')
def giao_dien_dang_ky():
    return render_template('register.html')


@app.route('/register', methods=['post'])
def xu_ly_dang_ky():
    name = request.form.get('name', '').strip()
    phone = request.form.get('phone', '').strip()
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')
    confirm = request.form.get('confirm', '')

    err_msg = None
    if not name or not username or not password or password != confirm:
        err_msg = 'Vui lòng nhập đầy đủ thông tin và xác nhận đúng mật khẩu.'
    elif dao.ten_dang_nhap_da_ton_tai(username):
        err_msg = 'Tên đăng nhập đã tồn tại.'
    else:
        dao.tao_khach_hang(name, phone, username, password)
        return redirect('/login')

    return render_template('register.html', err_msg=err_msg)


@app.route('/customer/bookings/check', methods=['post'])
@yeu_cau_khach_hang
def kiem_tra_dat_can_ho():
    try:
        rental_request = dao.gui_yeu_cau_thue(
            current_user.maTK,
            request.form.get('maCH', ''),
            request.form.get('soNguoi', '')
        )
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash(f'Đã gửi yêu cầu thuê căn hộ {rental_request.maCH}.', 'success')
    return redirect(url_for('trang_chu'))


@app.route('/owner/employees', methods=['get'])
@yeu_cau_chu
def danh_sach_nhan_vien():
    return render_template('owner/employees.html', employees=dao.lay_danh_sach_nhan_vien())


@app.route('/owner/employees', methods=['post'])
@yeu_cau_chu
def tao_nhan_vien_giao_dien():
    name = request.form.get('name', '').strip()
    phone = request.form.get('phone', '').strip()
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')
    confirm = request.form.get('confirm', '')

    if not name or not username or not password or password != confirm:
        flash('Vui lòng nhập đầy đủ thông tin và xác nhận đúng mật khẩu.', 'error')
    elif dao.ten_dang_nhap_da_ton_tai(username):
        flash('Tên đăng nhập đã tồn tại.', 'error')
    else:
        dao.tao_nhan_vien(name, phone, username, password)
        flash('Đã tạo tài khoản nhân viên.', 'success')

    return redirect(url_for('danh_sach_nhan_vien'))


@app.route('/owner/employees/<employee_id>/delete', methods=['post'])
@yeu_cau_chu
def xoa_nhan_vien_giao_dien(employee_id):
    try:
        dao.xoa_nhan_vien(employee_id)
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash('Đã xóa nhân viên và tài khoản đăng nhập.', 'success')
    return redirect(url_for('danh_sach_nhan_vien'))


@app.route('/owner/apartments', methods=['get'])
@yeu_cau_chu
def danh_sach_can_ho_chu_so_huu():
    page_size = 3
    try:
        page = max(int(request.args.get('page', 1)), 1)
    except ValueError:
        abort(400, description='Trang phải là số nguyên dương.')

    return render_template(
        'owner/apartments.html',
        apartments=dao.lay_danh_sach_can_ho_quan_ly(page=page, page_size=page_size),
        page=page,
        pages=max(math.ceil(dao.dem_so_can_ho() / page_size), 1)
    )


@app.route('/owner/apartments', methods=['post'])
@yeu_cau_chu
def them_can_ho_giao_dien():
    try:
        apartment = dao.tao_can_ho(
            ma_ch=request.form.get('maCH', ''),
            area=request.form.get('dienTich', ''),
            room_type=request.form.get('loaiPhong', ''),
            status=request.form.get('tinhTrang', '')
        )
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash(f'Đã thêm căn hộ {apartment.maCH}.', 'success')
    return redirect(url_for('danh_sach_can_ho_chu_so_huu'))


@app.route('/owner/apartments/<ma_ch>/edit', methods=['get'])
@yeu_cau_chu
def lay_thong_tin_can_ho_giao_dien(ma_ch):
    apartment = dao.tim_can_ho(ma_ch)
    if apartment is None:
        abort(404)
    return render_template('owner/apartment_edit.html', apartment=apartment)


@app.route('/owner/apartments/<ma_ch>/edit', methods=['post'])
@yeu_cau_chu
def cap_nhat_can_ho_giao_dien(ma_ch):
    try:
        apartment = dao.cap_nhat_can_ho(
            ma_ch=ma_ch,
            area=request.form.get('dienTich', ''),
            room_type=request.form.get('loaiPhong', ''),
            status=request.form.get('tinhTrang', ''),
            new_ma_ch=request.form.get('maCH', '')
        )
    except ValueError as error:
        flash(str(error), 'error')
        return redirect(url_for('lay_thong_tin_can_ho_giao_dien', ma_ch=ma_ch))

    flash(f'Đã cập nhật căn hộ {apartment.maCH}.', 'success')
    return redirect(url_for('danh_sach_can_ho_chu_so_huu'))


@app.route('/owner/apartments/<ma_ch>/delete', methods=['post'])
@yeu_cau_chu
def xoa_can_ho_giao_dien(ma_ch):
    try:
        dao.xoa_can_ho(ma_ch)
    except ValueError as error:
        flash(str(error), 'error')
    else:
        flash(f'Đã xóa căn hộ {ma_ch}.', 'success')
    return redirect(url_for('danh_sach_can_ho_chu_so_huu'))


@app.route(
    '/employee/contracts',
    methods=['get'],
    endpoint='employee_contracts_view'
)
@yeu_cau_nhan_vien
def nhap_thong_tin():
    rule_error = None
    try:
        max_tenants = dao.lay_so_nguoi_toi_da()
    except ValueError as error:
        max_tenants = None
        rule_error = str(error)

    active_contracts, expired_contracts, other_contracts = _phan_nhom_hop_dong(
        dao.lay_danh_sach_hop_dong()
    )

    return render_template(
        'employee/contracts.html',
        apartments=dao.lay_can_ho_trong(),
        customers=dao.lay_danh_sach_khach_hang(),
        active_contracts=active_contracts,
        expired_contracts=expired_contracts,
        other_contracts=other_contracts,
        rental_requests=dao.lay_danh_sach_yeu_cau_thue(),
        max_tenants=max_tenants,
        rule_error=rule_error
    )


def hien_thi_ket_qua(message=None, error=None, endpoint='employee_receipts_view'):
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
@yeu_cau_nhan_vien
def them_hop_dong():
    try:
        contract = dao.them_hop_dong(
            employee_account_id=current_user.maTK,
            apartment_id=request.form.get('maCH', ''),
            tenant_ids=request.form.getlist('maKH'),
            start_date=request.form.get('ngayBatDau', ''),
            duration_months=request.form.get('thoiHanThang', ''),
            rent=request.form.get('giaThue', ''),
            deposit=request.form.get('tienCoc', '')
        )
    except ValueError as error:
        return hien_thi_ket_qua(error=error, endpoint='employee_contracts_view')
    return hien_thi_ket_qua(
        message=f'Đã lập hợp đồng {contract.maHD}.',
        endpoint='employee_contracts_view'
    )


@app.route(
    '/employee/rental-requests/<request_id>/accept',
    methods=['post'],
    endpoint='accept_rental_request_view'
)
@yeu_cau_nhan_vien
def tiep_nhan_yeu_cau(request_id):
    try:
        contract = dao.tiep_nhan_yeu_cau_thue(
            request_id=request_id,
            employee_account_id=current_user.maTK,
            start_date=request.form.get('ngayBatDau', ''),
            duration_months=request.form.get('thoiHanThang', ''),
            rent=request.form.get('giaThue', ''),
            deposit=request.form.get('tienCoc', '')
        )
    except ValueError as error:
        return hien_thi_ket_qua(error=error, endpoint='employee_contracts_view')
    return hien_thi_ket_qua(
        message=f'Đã tiếp nhận yêu cầu và lập hợp đồng {contract.maHD}.',
        endpoint='employee_contracts_view'
    )


@app.route(
    '/employee/rental-requests/<request_id>/reject',
    methods=['post'],
    endpoint='reject_rental_request_view'
)
@yeu_cau_nhan_vien
def tu_choi_yeu_cau(request_id):
    try:
        dao.tu_choi_yeu_cau_thue(request_id)
    except ValueError as error:
        return hien_thi_ket_qua(error=error, endpoint='employee_contracts_view')
    return hien_thi_ket_qua(
        message='Đã từ chối yêu cầu thuê.',
        endpoint='employee_contracts_view'
    )


@app.route(
    '/employee/receipts',
    methods=['get'],
    endpoint='employee_receipts_view'
)
@yeu_cau_nhan_vien
def chon_phieu_thu():
    try:
        receipts = dao.BoDieuKhienXacNhanThanhToan().lay_thong_tin(current_user.maTK)
        contracts_due = dao.lay_hop_dong_den_han_thu()
    except ValueError as error:
        flash(str(error), 'error')
        receipts = []
        contracts_due = []

    (
        unpaid_receipts,
        payment_pending_receipts,
        paid_receipts,
        other_receipts
    ) = _phan_nhom_phieu_thu(receipts)

    fee_types = dao.lay_danh_sach_loai_phi()
    fee_prices = {}
    fee_price_errors = {}
    for fee in fee_types:
        try:
            fee_prices[fee.maLoaiPhi] = dao.lay_don_gia_loai_phi(fee)
        except ValueError as error:
            fee_price_errors[fee.maLoaiPhi] = str(error)
    contracts_to_bill = [
        contract for contract, receipt in contracts_due if receipt is None
    ]

    return render_template(
        'employee/receipts.html',
        contracts=contracts_to_bill,
        fee_types=fee_types,
        fee_prices=fee_prices,
        fee_price_errors=fee_price_errors,
        unpaid_receipts=unpaid_receipts,
        payment_pending_receipts=payment_pending_receipts,
        paid_receipts=paid_receipts,
        other_receipts=other_receipts,
        contracts_due=contracts_due,
        billing_period=date.today().strftime('%Y-%m')
    )


@app.route(
    '/employee/receipts',
    methods=['post'],
    endpoint='create_receipt_view'
)
@yeu_cau_nhan_vien
def nhap_chi_so():
    quantities = {
        fee.maLoaiPhi: request.form.get(f'quantity_{fee.maLoaiPhi}', '0')
        for fee in dao.lay_danh_sach_loai_phi()
    }
    try:
        receipt = dao.lap_phieu_thu(
            employee_account_id=current_user.maTK,
            contract_id=request.form.get('maHD', ''),
            billing_period=request.form.get('kyThu', ''),
            quantities=quantities
        )
    except ValueError as error:
        return hien_thi_ket_qua(error=error, endpoint='employee_receipts_view')
    return hien_thi_ket_qua(
        message=f'Đã lập phiếu thu {receipt.maPhieuThu}.',
        endpoint='employee_receipts_view'
    )


@app.route(
    '/employee/receipts/<receipt_id>/confirm',
    methods=['post'],
    endpoint='confirm_receipt_payment_view'
)
@yeu_cau_nhan_vien
def xac_nhan_click(receipt_id):
    try:
        receipt = dao.BoDieuKhienXacNhanThanhToan().xac_nhan_thanh_toan(
            current_user.maTK, receipt_id
        )
    except ValueError as error:
        return hien_thi_ket_qua(error=error, endpoint='employee_receipts_view')
    return hien_thi_ket_qua(
        message=f'Đã xác nhận thanh toán phiếu thu {receipt.maPhieuThu}.',
        endpoint='employee_receipts_view'
    )


@app.route(
    '/customer/receipts',
    methods=['get'],
    endpoint='customer_receipts_view'
)
@yeu_cau_khach_hang
def chon_tra_cuu():
    try:
        receipts = dao.lay_danh_sach(current_user.maTK)
    except ValueError as error:
        flash(str(error), 'error')
        receipts = []
    (
        unpaid_receipts,
        payment_pending_receipts,
        paid_receipts,
        other_receipts
    ) = _phan_nhom_phieu_thu(receipts)
    return render_template(
        'customer/receipts.html',
        unpaid_receipts=unpaid_receipts,
        payment_pending_receipts=payment_pending_receipts,
        paid_receipts=paid_receipts,
        other_receipts=other_receipts
    )


@app.route(
    '/customer/receipts/<receipt_id>/pay',
    methods=['post'],
    endpoint='request_receipt_payment_view'
)
@yeu_cau_khach_hang
def thanh_toan_click(receipt_id):
    try:
        receipt = dao.thanh_toan(current_user.maTK, receipt_id)
    except ValueError as error:
        return hien_thi_ket_qua(
            error=error,
            endpoint='customer_receipts_view'
        )
    return hien_thi_ket_qua(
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
@yeu_cau_khach_hang
def xem_hop_dong():
    try:
        contracts = dao.lay_hop_dong_cua_khach_hang(current_user.maTK)
        rental_requests = dao.lay_yeu_cau_thue_cua_khach_hang(current_user.maTK)
    except ValueError as error:
        flash(str(error), 'error')
        contracts = []
        rental_requests = []
    active_contracts, expired_contracts, other_contracts = _phan_nhom_hop_dong(
        contracts
    )
    return render_template(
        'customer/contracts.html',
        active_contracts=active_contracts,
        expired_contracts=expired_contracts,
        other_contracts=other_contracts,
        rental_requests=rental_requests
    )


@login.user_loader
def lay_tai_khoan(account_id):
    return dao.tim_tai_khoan(account_id)


if __name__ == '__main__':
    with app.app_context():
        from eapp import admin
        db.create_all()
        app.run(debug=True)
