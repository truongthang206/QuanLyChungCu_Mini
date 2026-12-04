import calendar
import hashlib
import hmac
import math
import uuid
from datetime import date

from sqlalchemy.exc import IntegrityError
from eapp import app, db
from eapp.models import (
    CanHo,
    ChiTietHopDong,
    ChiTietPhieuThu,
    ChuHo,
    HopDong,
    KhachHang,
    LoaiPhi,
    NhanVien,
    PhieuThu,
    QuyDinh,
    TaiKhoan,
    normalize_account_value,
)
from werkzeug.security import check_password_hash, generate_password_hash


AVAILABLE_APARTMENT_STATUSES = {'trong', 'dangtrong', 'controng', 'available', 'vacant'}
UNPAID_RECEIPT_STATUS = 'Chưa thanh toán'
PAYMENT_PENDING_STATUS = 'Chờ xác nhận'
PAID_RECEIPT_STATUS = 'Đã thanh toán'


def load_apartments(kw=None, page=1):
    query = CanHo.query
    if kw:
        query = query.filter(
            CanHo.maCH.contains(kw)
            | CanHo.loaiPhong.contains(kw)
            | CanHo.tinhTrang.contains(kw)
        )

    page_size = app.config['PAGE_SIZE']
    start = max(page - 1, 0) * page_size
    return query.order_by(CanHo.maCH).slice(start, start + page_size).all()


def count_apartments(kw=None):
    query = CanHo.query
    if kw:
        query = query.filter(
            CanHo.maCH.contains(kw)
            | CanHo.loaiPhong.contains(kw)
            | CanHo.tinhTrang.contains(kw)
        )
    return query.count()


def load_apartments_for_management():
    return CanHo.query.order_by(CanHo.maCH).all()


def get_apartment(ma_ch):
    return db.session.get(CanHo, ma_ch)


def _validate_apartment_fields(ma_ch, area, room_type, status):
    ma_ch = ma_ch.strip()
    room_type = room_type.strip()
    status = status.strip()

    if not ma_ch or len(ma_ch) > 20:
        raise ValueError('Mã căn hộ phải có từ 1 đến 20 ký tự.')
    if not room_type or len(room_type) > 50:
        raise ValueError('Loại phòng phải có từ 1 đến 50 ký tự.')
    if not status or len(status) > 30:
        raise ValueError('Tình trạng phải có từ 1 đến 30 ký tự.')
    try:
        area = float(area)
    except (TypeError, ValueError) as error:
        raise ValueError('Diện tích phải là số hợp lệ.') from error
    if not math.isfinite(area) or area <= 0:
        raise ValueError('Diện tích phải lớn hơn 0.')
    return ma_ch, area, room_type, status


def create_apartment(ma_ch, area, room_type, status):
    ma_ch, area, room_type, status = _validate_apartment_fields(
        ma_ch, area, room_type, status
    )
    if db.session.get(CanHo, ma_ch) is not None:
        raise ValueError('Mã căn hộ đã tồn tại.')

    apartment = CanHo(
        maCH=ma_ch,
        dienTich=area,
        loaiPhong=room_type,
        tinhTrang=status
    )
    db.session.add(apartment)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể thêm căn hộ; mã căn hộ có thể đã tồn tại.') from error
    return apartment


def update_apartment(ma_ch, area, room_type, status):
    apartment = db.session.get(CanHo, ma_ch)
    if apartment is None:
        raise ValueError('Không tìm thấy căn hộ.')

    _, area, room_type, status = _validate_apartment_fields(
        ma_ch, area, room_type, status
    )
    apartment.dienTich = area
    apartment.loaiPhong = room_type
    apartment.tinhTrang = status
    db.session.commit()
    return apartment


def delete_apartment(ma_ch):
    apartment = db.session.get(CanHo, ma_ch)
    if apartment is None:
        raise ValueError('Không tìm thấy căn hộ.')
    if apartment.hop_dong:
        raise ValueError('Không thể xóa căn hộ đã được ghi nhận trong hợp đồng.')

    db.session.delete(apartment)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể xóa căn hộ đang được dữ liệu khác tham chiếu.') from error


def get_available_apartments():
    return [
        apartment
        for apartment in CanHo.query.order_by(CanHo.maCH).all()
        if normalize_account_value(apartment.tinhTrang) in AVAILABLE_APARTMENT_STATUSES
    ]


def validate_booking_selection(apartment_id, tenant_count):
    apartment = get_apartment(apartment_id)
    if apartment is None:
        raise ValueError('Không tìm thấy căn hộ.')
    if normalize_account_value(apartment.tinhTrang) not in AVAILABLE_APARTMENT_STATUSES:
        raise ValueError('Căn hộ không còn trống.')

    try:
        tenant_count = int(tenant_count)
    except (TypeError, ValueError) as error:
        raise ValueError('Số người thuê phải là số nguyên dương.') from error
    if tenant_count <= 0:
        raise ValueError('Số người thuê phải là số nguyên dương.')

    maximum = get_max_tenants()
    if tenant_count > maximum:
        raise ValueError(f'Số người thuê không được vượt quá {maximum}.')
    return apartment


def load_customers():
    return KhachHang.query.order_by(KhachHang.hoTen).all()


def load_contracts():
    return HopDong.query.order_by(HopDong.ngayBatDau.desc()).all()


def load_fee_types():
    return LoaiPhi.query.order_by(LoaiPhi.loaiPhi).all()


def load_receipts():
    return PhieuThu.query.order_by(
        PhieuThu.kyThu.desc(), PhieuThu.maPhieuThu.desc()
    ).all()


def _customer_contract_ids(account_id):
    customer = KhachHang.query.filter_by(maTK=account_id).first()
    if customer is None:
        raise ValueError('Tài khoản khách hàng chưa được liên kết với hồ sơ khách hàng.')

    contract_ids = {
        detail.maHD
        for detail in ChiTietHopDong.query.filter_by(maKH=customer.maKH).all()
    }
    contract_ids.update(
        contract.maHD
        for contract in HopDong.query.all()
        if customer.maKH in (contract.dsMaNguoiThue or [])
    )
    return contract_ids


def load_customer_receipts(account_id):
    contract_ids = _customer_contract_ids(account_id)
    if not contract_ids:
        return []
    return PhieuThu.query.filter(PhieuThu.maHD.in_(contract_ids)).order_by(
        PhieuThu.kyThu.desc(), PhieuThu.maPhieuThu.desc()
    ).all()


def create_receipt(employee_account_id, contract_id, billing_period, quantities):
    employee = NhanVien.query.filter_by(maTK=employee_account_id).first()
    if employee is None:
        raise ValueError('Tài khoản nhân viên chưa được liên kết với hồ sơ nhân viên.')

    contract = db.session.get(HopDong, contract_id)
    if contract is None:
        raise ValueError('Không tìm thấy hợp đồng.')
    try:
        parsed_period = date.fromisoformat(f'{billing_period}-01')
    except (TypeError, ValueError) as error:
        raise ValueError('Kỳ thu phải có định dạng YYYY-MM hợp lệ.') from error
    if parsed_period.strftime('%Y-%m') != billing_period:
        raise ValueError('Kỳ thu phải có định dạng YYYY-MM hợp lệ.')

    if PhieuThu.query.filter_by(maHD=contract_id, kyThu=billing_period).first():
        raise ValueError('Hợp đồng đã có phiếu thu cho kỳ này.')

    fee_types = load_fee_types()
    if not fee_types:
        raise ValueError('Chưa có loại phí để lập phiếu thu.')

    details = []
    total = 0.0
    for fee in fee_types:
        try:
            quantity = float(quantities.get(fee.maLoaiPhi, 0) or 0)
            unit_price = float(fee.donGia)
        except (TypeError, ValueError) as error:
            raise ValueError(f'Số lượng hoặc đơn giá của {fee.loaiPhi} không hợp lệ.') from error
        if not math.isfinite(quantity) or quantity < 0:
            raise ValueError(f'Số lượng {fee.loaiPhi} phải là số không âm hợp lệ.')
        if not math.isfinite(unit_price) or unit_price < 0:
            raise ValueError(f'Đơn giá {fee.loaiPhi} phải là số không âm hợp lệ.')
        if quantity == 0:
            continue

        amount = quantity * unit_price
        if not math.isfinite(amount):
            raise ValueError(f'Thành tiền của {fee.loaiPhi} vượt quá giới hạn.')
        total += amount
        details.append(ChiTietPhieuThu(
            maLoaiPhi=fee.maLoaiPhi,
            soLuong=quantity,
            thanhTien=amount
        ))

    if not details:
        raise ValueError('Vui lòng nhập số lượng cho ít nhất một loại phí.')
    if not math.isfinite(total):
        raise ValueError('Tổng phiếu thu vượt quá giới hạn.')

    receipt = PhieuThu(
        maPhieuThu=f'PT{uuid.uuid4().hex[:12].upper()}',
        kyThu=billing_period,
        tongCong=total,
        trangThai=UNPAID_RECEIPT_STATUS,
        nhan_vien=employee,
        hop_dong=contract,
        chi_tiet=details
    )
    db.session.add(receipt)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể lưu phiếu thu do dữ liệu liên quan đã thay đổi.') from error
    return receipt


def request_receipt_payment(account_id, receipt_id):
    contract_ids = _customer_contract_ids(account_id)
    receipt = db.session.get(PhieuThu, receipt_id)
    if receipt is None or receipt.maHD not in contract_ids:
        raise ValueError('Không tìm thấy phiếu thu của khách hàng này.')
    if normalize_account_value(receipt.trangThai) != normalize_account_value(
        UNPAID_RECEIPT_STATUS
    ):
        raise ValueError('Phiếu thu không ở trạng thái có thể yêu cầu thanh toán.')

    receipt.trangThai = PAYMENT_PENDING_STATUS
    db.session.commit()
    return receipt


def confirm_receipt_payment(employee_account_id, receipt_id):
    employee = NhanVien.query.filter_by(maTK=employee_account_id).first()
    if employee is None:
        raise ValueError('Tài khoản nhân viên chưa được liên kết với hồ sơ nhân viên.')

    receipt = db.session.get(PhieuThu, receipt_id)
    if receipt is None:
        raise ValueError('Không tìm thấy phiếu thu.')
    if normalize_account_value(receipt.trangThai) != normalize_account_value(
        PAYMENT_PENDING_STATUS
    ):
        raise ValueError('Phiếu thu chưa có yêu cầu thanh toán cần xác nhận.')

    receipt.trangThai = PAID_RECEIPT_STATUS
    db.session.commit()
    return receipt


def get_max_tenants():
    rule = QuyDinh.query.filter_by(key='soNguoiToiDa').first()
    if rule is None:
        raise ValueError('Chưa cấu hình QuyDinh với key soNguoiToiDa.')
    try:
        maximum = int(rule.value)
    except (TypeError, ValueError) as error:
        raise ValueError('Quy định soNguoiToiDa phải là số nguyên dương.') from error
    if maximum <= 0:
        raise ValueError('Quy định soNguoiToiDa phải là số nguyên dương.')
    return maximum


def _add_months(start_date, months):
    month_index = start_date.month - 1 + months
    year = start_date.year + month_index // 12
    month = month_index % 12 + 1
    day = min(start_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def create_contract(
    employee_account_id,
    apartment_id,
    tenant_ids,
    start_date,
    duration_months,
    rent,
    deposit
):
    employee = NhanVien.query.filter_by(maTK=employee_account_id).first()
    if employee is None:
        raise ValueError('Tài khoản nhân viên chưa được liên kết với hồ sơ nhân viên.')

    try:
        start_date = date.fromisoformat(start_date)
    except (TypeError, ValueError) as error:
        raise ValueError('Ngày bắt đầu không hợp lệ.') from error

    try:
        duration_months = int(duration_months)
    except (TypeError, ValueError) as error:
        raise ValueError('Thời hạn hợp đồng phải là số tháng nguyên dương.') from error
    if duration_months <= 0:
        raise ValueError('Thời hạn hợp đồng phải là số tháng nguyên dương.')

    try:
        end_date = _add_months(start_date, duration_months)
    except (OverflowError, ValueError) as error:
        raise ValueError('Thời hạn hợp đồng vượt quá giới hạn ngày hợp lệ.') from error

    try:
        rent = float(rent)
        deposit = float(deposit)
    except (TypeError, ValueError) as error:
        raise ValueError('Giá thuê và tiền cọc phải là số hợp lệ.') from error
    if not math.isfinite(rent) or rent <= 0:
        raise ValueError('Giá thuê phải lớn hơn 0.')
    if not math.isfinite(deposit) or deposit < 0:
        raise ValueError('Tiền cọc không được nhỏ hơn 0.')

    tenant_ids = list(dict.fromkeys(
        tenant_id.strip() for tenant_id in tenant_ids if tenant_id.strip()
    ))
    if not tenant_ids:
        raise ValueError('Hợp đồng phải có ít nhất một người thuê.')

    apartment = (
        CanHo.query.filter_by(maCH=apartment_id)
        .with_for_update()
        .first()
    )
    if apartment is None:
        raise ValueError('Không tìm thấy căn hộ.')
    if normalize_account_value(apartment.tinhTrang) not in AVAILABLE_APARTMENT_STATUSES:
        raise ValueError('Căn hộ không ở tình trạng trống.')

    maximum_tenants = get_max_tenants()
    if len(tenant_ids) > maximum_tenants:
        raise ValueError(f'Số người thuê không được vượt quá {maximum_tenants}.')

    customers = KhachHang.query.filter(KhachHang.maKH.in_(tenant_ids)).all()
    if len(customers) != len(tenant_ids):
        raise ValueError('Danh sách có mã khách hàng không tồn tại.')

    contract = HopDong(
        maHD=f'HD{uuid.uuid4().hex[:12].upper()}',
        dsMaNguoiThue=tenant_ids,
        ngayBatDau=start_date,
        ngayKetThuc=end_date,
        giaThue=rent,
        tienCoc=deposit,
        trangThai='Đang thuê',
        nhan_vien=employee,
        can_ho=apartment
    )
    contract.chi_tiet = [
        ChiTietHopDong(maKH=tenant_id, ngayKy=date.today())
        for tenant_id in tenant_ids
    ]
    apartment.tinhTrang = 'Đang thuê'

    db.session.add(contract)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể lưu hợp đồng do dữ liệu liên quan đã thay đổi.') from error
    return contract


def authenticate(username, password):
    password = password.strip()
    if not password:
        return None

    account = TaiKhoan.query.filter_by(tenDangNhap=username.strip()).first()
    if account is None:
        return None

    stored_password = account.matKhau
    if stored_password.startswith(('scrypt:', 'pbkdf2:')):
        try:
            return account if check_password_hash(stored_password, password) else None
        except ValueError:
            return None

    legacy_md5 = hashlib.md5(password.encode('utf-8')).hexdigest()
    if not (
        hmac.compare_digest(stored_password.lower(), legacy_md5)
        or hmac.compare_digest(stored_password, password)
    ):
        return None

    account.matKhau = generate_password_hash(password)
    db.session.commit()
    return account


def get_account_by_id(account_id):
    return db.session.get(TaiKhoan, account_id)


def username_exists(username):
    return TaiKhoan.query.filter_by(tenDangNhap=username.strip()).first() is not None


def create_customer(name, phone, username, password):
    token = uuid.uuid4().hex[:12].upper()
    account = TaiKhoan(
        maTK=f'TK{token}',
        tenDangNhap=username.strip(),
        matKhau=generate_password_hash(password.strip()),
        vaiTro='KhachHang',
        trangThai='HoatDong'
    )
    customer = KhachHang(
        maKH=f'KH{token}',
        hoTen=name.strip(),
        SDT=phone.strip() if phone else None,
        tai_khoan=account
    )

    db.session.add_all([account, customer])
    db.session.commit()


def load_employees():
    return NhanVien.query.order_by(NhanVien.hoTen).all()


def create_employee(name, phone, username, password):
    token = uuid.uuid4().hex[:12].upper()
    account = TaiKhoan(
        maTK=f'TK{token}',
        tenDangNhap=username.strip(),
        matKhau=generate_password_hash(password.strip()),
        vaiTro='NhanVien',
        trangThai='HoatDong'
    )
    employee = NhanVien(
        maNV=f'NV{token}',
        hoTen=name.strip(),
        SDT=phone.strip() if phone else None,
        tai_khoan=account
    )

    db.session.add(employee)
    db.session.commit()
    return employee


def delete_employee(employee_id):
    employee = db.session.get(NhanVien, employee_id)
    if employee is None:
        raise ValueError('Không tìm thấy nhân viên.')
    if employee.hop_dong or employee.phieu_thu:
        raise ValueError('Không thể xóa nhân viên đã được ghi nhận trong hợp đồng hoặc phiếu thu.')

    account = employee.tai_khoan
    if account and (account.chu_ho or account.khach_hang):
        raise ValueError('Tài khoản này còn được liên kết với vai trò khác.')
    if account:
        account.nhan_vien = None
        db.session.flush()

    db.session.delete(employee)
    if account:
        db.session.delete(account)
    db.session.commit()


def load_overview():
    return [
        ('Tài khoản', TaiKhoan.query.count()),
        ('Nhân viên', NhanVien.query.count()),
        ('Phiếu thu', PhieuThu.query.count()),
        ('Loại phí', LoaiPhi.query.count()),
        ('Chi tiết phiếu thu', ChiTietPhieuThu.query.count()),
        ('Hợp đồng', HopDong.query.count()),
        ('Căn hộ', CanHo.query.count()),
        ('Khách hàng', KhachHang.query.count()),
        ('Chi tiết hợp đồng', ChiTietHopDong.query.count()),
        ('Chủ hộ', ChuHo.query.count()),
        ('Quy định', QuyDinh.query.count()),
    ]
