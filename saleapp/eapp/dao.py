import hashlib
import hmac
import math
import uuid
from datetime import date

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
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
    YeuCauThue,
    normalize_account_value,
)
from werkzeug.security import check_password_hash, generate_password_hash


AVAILABLE_APARTMENT_STATUSES = {'trong', 'dangtrong', 'controng', 'available', 'vacant'}
ACTIVE_CONTRACT_STATUSES = {'dangthue', 'conhieuluc', 'active'}
UNPAID_RECEIPT_STATUS = 'Chưa thanh toán'
PAYMENT_PENDING_STATUS = 'Chờ xác nhận'
PAID_RECEIPT_STATUS = 'Đã thanh toán'


def layDanhSachCanHo(kw=None, page=1):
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


def demSoCanHo(kw=None):
    query = CanHo.query
    if kw:
        query = query.filter(
            CanHo.maCH.contains(kw)
            | CanHo.loaiPhong.contains(kw)
            | CanHo.tinhTrang.contains(kw)
        )
    return query.count()


def layDanhSachCanHoQuanLy():
    return CanHo.query.order_by(CanHo.maCH).all()


def timCanHo(ma_ch):
    return db.session.get(CanHo, ma_ch)


def _kiemTraThongTinCanHo(ma_ch, area, room_type, status):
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


def taoCanHo(ma_ch, area, room_type, status):
    ma_ch, area, room_type, status = _kiemTraThongTinCanHo(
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


def capNhatCanHo(ma_ch, area, room_type, status):
    apartment = db.session.get(CanHo, ma_ch)
    if apartment is None:
        raise ValueError('Không tìm thấy căn hộ.')

    _, area, room_type, status = _kiemTraThongTinCanHo(
        ma_ch, area, room_type, status
    )
    apartment.dienTich = area
    apartment.loaiPhong = room_type
    apartment.tinhTrang = status
    db.session.commit()
    return apartment


def xoaCanHo(ma_ch):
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


def layCanHoTrong():
    return [
        apartment
        for apartment in CanHo.query.order_by(CanHo.maCH).all()
        if normalize_account_value(apartment.tinhTrang) in AVAILABLE_APARTMENT_STATUSES
    ]


def kiemTraLuaChonDatCanHo(apartment_id, tenant_count):
    apartment = timCanHo(apartment_id)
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

    maximum = laySoNguoiToiDa()
    if tenant_count > maximum:
        raise ValueError(f'Số người thuê không được vượt quá {maximum}.')
    return apartment


def guiYeuCauThue(account_id, apartment_id, tenant_count):
    customer = KhachHang.query.filter_by(maTK=account_id).first()
    if customer is None:
        raise ValueError('Tài khoản khách hàng chưa được liên kết với hồ sơ khách hàng.')

    apartment = kiemTraLuaChonDatCanHo(apartment_id, tenant_count)
    try:
        tenant_count = int(tenant_count)
    except (TypeError, ValueError) as error:
        raise ValueError('Số người thuê phải là số nguyên dương.') from error

    existing = YeuCauThue.query.filter(
        YeuCauThue.maKH == customer.maKH,
        YeuCauThue.maCH == apartment.maCH,
        YeuCauThue.trangThai == 'Chờ tiếp nhận'
    ).first()
    if existing is not None:
        raise ValueError('Bạn đã gửi yêu cầu thuê căn hộ này và đang chờ nhân viên tiếp nhận.')

    apartment.tinhTrang = 'Đang thuê'
    request = YeuCauThue(
        maYC=f'YC{uuid.uuid4().hex[:12].upper()}',
        maKH=customer.maKH,
        maCH=apartment.maCH,
        soNguoi=tenant_count,
        trangThai='Chờ tiếp nhận'
    )
    db.session.add(request)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể gửi yêu cầu thuê căn hộ.') from error
    return request


def layDanhSachYeuCauThue():
    return YeuCauThue.query.filter_by(trangThai='Chờ tiếp nhận').order_by(
        YeuCauThue.ngayYeuCau.desc(), YeuCauThue.maYC.desc()
    ).all()


def tuChoiYeuCauThue(request_id):
    rental_request = db.session.get(YeuCauThue, request_id)
    if rental_request is None or rental_request.trangThai != 'Chờ tiếp nhận':
        raise ValueError('Không tìm thấy yêu cầu thuê đang chờ tiếp nhận.')
    rental_request.trangThai = 'Đã từ chối'
    rental_request.can_ho.tinhTrang = 'Trống'
    db.session.commit()


def tiepNhanYeuCauThue(
    request_id,
    employee_account_id,
    start_date,
    duration_months,
    rent,
    deposit
):
    rental_request = db.session.get(YeuCauThue, request_id)
    if rental_request is None or rental_request.trangThai != 'Chờ tiếp nhận':
        raise ValueError('Không tìm thấy yêu cầu thuê đang chờ tiếp nhận.')

    rental_request.can_ho.tinhTrang = 'Trống'
    contract = themHopDong(
        employee_account_id=employee_account_id,
        apartment_id=rental_request.maCH,
        tenant_ids=[rental_request.maKH],
        start_date=start_date,
        duration_months=duration_months,
        rent=rent,
        deposit=deposit
    )
    rental_request.trangThai = 'Đã tiếp nhận'
    db.session.commit()
    return contract


def layYeuCauThueCuaKhachHang(account_id):
    customer = KhachHang.query.filter_by(maTK=account_id).first()
    if customer is None:
        raise ValueError('Tài khoản khách hàng chưa được liên kết với hồ sơ khách hàng.')
    return YeuCauThue.query.filter_by(maKH=customer.maKH).order_by(
        YeuCauThue.ngayYeuCau.desc(), YeuCauThue.maYC.desc()
    ).all()


def layDanhSachKhachHang():
    return KhachHang.query.order_by(KhachHang.hoTen).all()


def layDanhSachHopDong():
    return HopDong.query.order_by(HopDong.ngayBatDau.desc()).all()


def layDanhSachLoaiPhi():
    return LoaiPhi.query.order_by(LoaiPhi.loaiPhi).all()


def timLoaiPhi(ma_loai_phi):
    return db.session.get(LoaiPhi, ma_loai_phi)


def taoLoaiPhi(name, price):
    name = (name or '').strip()
    try:
        price = float(price)
    except (TypeError, ValueError) as error:
        raise ValueError('Đơn giá loại phí phải là số không âm hợp lệ.') from error
    if not name:
        raise ValueError('Tên loại phí không được để trống.')
    if not math.isfinite(price) or price < 0:
        raise ValueError('Đơn giá loại phí phải là số không âm hợp lệ.')

    fee = LoaiPhi(
        maLoaiPhi=f'LP{uuid.uuid4().hex[:18].upper()}',
        loaiPhi=name,
        donGia=price
    )
    rule = QuyDinh(
        maQD=f'QD{uuid.uuid4().hex[:12].upper()}',
        key=fee.maLoaiPhi,
        value=str(price)
    )
    db.session.add_all((fee, rule))
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể thêm loại phí.') from error
    return fee


def capNhatLoaiPhi(ma_loai_phi, name, price):
    fee = db.session.get(LoaiPhi, ma_loai_phi)
    if fee is None:
        raise ValueError('Không tìm thấy loại phí.')

    name = (name or '').strip()
    try:
        price = float(price)
    except (TypeError, ValueError) as error:
        raise ValueError('Đơn giá loại phí phải là số không âm hợp lệ.') from error
    if not name:
        raise ValueError('Tên loại phí không được để trống.')
    if not math.isfinite(price) or price < 0:
        raise ValueError('Đơn giá loại phí phải là số không âm hợp lệ.')

    fee.loaiPhi = name
    fee.donGia = price
    rule = QuyDinh.query.filter_by(key=fee.maLoaiPhi).first()
    if rule is None:
        db.session.add(QuyDinh(
            maQD=f'QD{uuid.uuid4().hex[:12].upper()}',
            key=fee.maLoaiPhi,
            value=str(price)
        ))
    else:
        rule.value = str(price)

    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể cập nhật loại phí.') from error
    return fee


def xoaLoaiPhi(ma_loai_phi):
    fee = db.session.get(LoaiPhi, ma_loai_phi)
    if fee is None:
        raise ValueError('Không tìm thấy loại phí.')
    if ChiTietPhieuThu.query.filter_by(maLoaiPhi=ma_loai_phi).first() is not None:
        raise ValueError('Không thể xóa loại phí đã được sử dụng trong phiếu thu.')

    rule = QuyDinh.query.filter_by(key=ma_loai_phi).first()
    if rule is not None:
        db.session.delete(rule)
    db.session.delete(fee)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể xóa loại phí đang được dữ liệu khác tham chiếu.') from error


def _tenLoaiPhiTrongThongBao(loai_phi):
    ten_loai_phi = {
        'dien': 'Điện',
        'nuoc': 'Nước',
        'dichvu': 'Dịch vụ',
    }
    return ten_loai_phi.get(
        normalize_account_value(loai_phi),
        loai_phi
    )


def _dongBoTongCongPhieuThu(receipts):
    updates = []
    for receipt in receipts:
        try:
            rent = float(receipt.hop_dong.giaThue)
            if not math.isfinite(rent) or rent <= 0:
                raise ValueError
            total = rent
            for detail in receipt.chi_tiet:
                amount = float(detail.thanhTien)
                if not math.isfinite(amount) or amount < 0:
                    raise ValueError
                total += amount
            previous_total = float(receipt.tongCong)
        except (TypeError, ValueError) as error:
            raise ValueError(
                f'Tổng tiền của phiếu {receipt.maPhieuThu} không hợp lệ.'
            ) from error

        if not math.isfinite(total) or total < 0:
            raise ValueError(
                f'Tổng tiền của phiếu {receipt.maPhieuThu} không hợp lệ.'
            )
        if not math.isclose(previous_total, total, rel_tol=1e-12, abs_tol=1e-9):
            updates.append((receipt, total))

    for receipt, total in updates:
        receipt.tongCong = total
    if updates:
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            raise
    return receipts


def _capNhatHopDongDaThanhToanKyCuoi(receipts):
    contracts_to_close = {}
    for receipt in receipts:
        contract = receipt.hop_dong
        if (
            normalize_account_value(receipt.trangThai)
            == normalize_account_value(PAID_RECEIPT_STATUS)
            and contract is not None
            and normalize_account_value(contract.trangThai) in ACTIVE_CONTRACT_STATUSES
            and contract.kiemTraKyCuoi(receipt.kyThu)
        ):
            contracts_to_close[contract.maHD] = contract

    if not contracts_to_close:
        return False

    completed_contract_ids = set(contracts_to_close)
    for contract in contracts_to_close.values():
        has_other_active_contract = contract.can_ho is not None and any(
            other.maHD not in completed_contract_ids
            and normalize_account_value(other.trangThai) in ACTIVE_CONTRACT_STATUSES
            for other in contract.can_ho.hop_dong
        )
        contract.ketThucHopDong(
            giai_phong_can_ho=not has_other_active_contract
        )
    return True


def layDanhSachPhieuThu():
    receipts = PhieuThu.timPhieuThu()
    receipts = _dongBoTongCongPhieuThu(receipts)
    if _capNhatHopDongDaThanhToanKyCuoi(receipts):
        db.session.commit()
    return receipts


def _layMaHopDongKhachHang(account_id):
    customer = KhachHang.query.filter_by(maTK=account_id).first()
    if customer is None:
        raise ValueError('Tài khoản khách hàng chưa được liên kết với hồ sơ khách hàng.')

    contract_ids = {
        detail.maHD
        for detail in ChiTietHopDong.query.filter_by(maKH=customer.maKH).all()
    }
    return contract_ids


def layHopDongCuaKhachHang(account_id):
    contract_ids = _layMaHopDongKhachHang(account_id)
    if not contract_ids:
        return []
    return HopDong.query.filter(
        HopDong.maHD.in_(contract_ids)
    ).order_by(HopDong.ngayBatDau.desc(), HopDong.maHD).all()


def layDanhSach(account_id):
    contract_ids = _layMaHopDongKhachHang(account_id)
    if not contract_ids:
        return []
    receipts = PhieuThu.timPhieuThu(contract_ids=contract_ids)
    return _dongBoTongCongPhieuThu(receipts)


def layPhieuThuKhachHang(account_id):
    return layDanhSach(account_id)


def layThongTin(contract_id, billing_period):
    contract = HopDong.timHopDong(contract_id)
    if contract is None:
        raise ValueError('Không tìm thấy hợp đồng.')
    try:
        parsed_period = date.fromisoformat(f'{billing_period}-01')
    except (TypeError, ValueError) as error:
        raise ValueError('Kỳ thu phải có định dạng YYYY-MM hợp lệ.') from error
    if parsed_period.strftime('%Y-%m') != billing_period:
        raise ValueError('Kỳ thu phải có định dạng YYYY-MM hợp lệ.')

    if PhieuThu.kiemTraTonTai(contract_id, billing_period):
        raise ValueError('Hợp đồng đã có phiếu thu cho kỳ này.')

    today = date.today()
    contract_status = normalize_account_value(contract.trangThai)
    if (
        contract_status not in ACTIVE_CONTRACT_STATUSES
        or contract.ngayBatDau > today
        or (contract.ngayKetThuc is not None and contract.ngayKetThuc < today)
    ):
        raise ValueError('Hợp đồng đã hết hiệu lực hoặc chưa đến ngày bắt đầu.')
    return contract


def tinhTongCong(rent, details):
    total = rent
    for detail in details:
        total += detail.thanhTien
    if not math.isfinite(total):
        raise ValueError('Tổng phiếu thu vượt quá giới hạn.')
    return total


def lapPhieuThu(employee_account_id, contract_id, billing_period, quantities):
    contract = layThongTin(contract_id, billing_period)

    employee = NhanVien.query.filter_by(maTK=employee_account_id).first()
    if employee is None:
        raise ValueError('Tài khoản nhân viên chưa được liên kết với hồ sơ nhân viên.')

    fee_types = layDanhSachLoaiPhi()
    try:
        rent = float(contract.giaThue)
    except (TypeError, ValueError) as error:
        raise ValueError('Giá thuê của hợp đồng không hợp lệ.') from error
    if not math.isfinite(rent) or rent <= 0:
        raise ValueError('Giá thuê của hợp đồng phải là số dương hợp lệ.')

    details = []
    total = rent
    for fee in fee_types:
        fee_name = _tenLoaiPhiTrongThongBao(fee.loaiPhi)
        try:
            quantity = float(quantities.get(fee.maLoaiPhi, 0) or 0)
            unit_price = fee.layDonGia()
        except (TypeError, ValueError) as error:
            raise ValueError(f'Số lượng hoặc đơn giá của {fee_name} không hợp lệ.') from error
        if not math.isfinite(quantity) or quantity < 0:
            raise ValueError(f'Số lượng {fee_name} phải là số không âm hợp lệ.')
        if not math.isfinite(unit_price) or unit_price < 0:
            raise ValueError(f'Đơn giá {fee_name} phải là số không âm hợp lệ.')
        if quantity == 0:
            continue

        detail = ChiTietPhieuThu.taoChiTiet(fee, quantity, unit_price)
        if not math.isfinite(detail.thanhTien):
            raise ValueError(f'Thành tiền của {fee_name} vượt quá giới hạn.')
        details.append(detail)

    total = tinhTongCong(rent, details)

    receipt = PhieuThu.taoPhieuThu(
        ky_thu=billing_period,
        tong_cong=total,
        trang_thai=UNPAID_RECEIPT_STATUS,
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


def taoPhieuThu(employee_account_id, contract_id, billing_period, quantities):
    return lapPhieuThu(employee_account_id, contract_id, billing_period, quantities)


def thanhToan(account_id, receipt_id):
    contract_ids = _layMaHopDongKhachHang(account_id)
    receipt = next(
        (
            candidate
            for candidate in PhieuThu.timPhieuThu(contract_ids=contract_ids)
            if candidate.maPhieuThu == receipt_id
        ),
        None
    )
    if receipt is None:
        raise ValueError('Không tìm thấy phiếu thu của khách hàng này.')
    if normalize_account_value(receipt.kiemTraTrangThai()) != normalize_account_value(
        UNPAID_RECEIPT_STATUS
    ):
        raise ValueError('Phiếu thu không ở trạng thái có thể yêu cầu thanh toán.')

    receipt.capNhatChoXacNhan(PAYMENT_PENDING_STATUS)
    db.session.commit()
    return receipt


def guiYeuCauThanhToan(account_id, receipt_id):
    return thanhToan(account_id, receipt_id)


class XacNhanThanhToanController:
    def layThongTin(self, employee_account_id):
        employee = NhanVien.query.filter_by(maTK=employee_account_id).first()
        if employee is None:
            raise ValueError('Tài khoản nhân viên chưa được liên kết với hồ sơ nhân viên.')
        return layDanhSachPhieuThu()

    def xacNhanThanhToan(self, employee_account_id, receipt_id):
        employee = NhanVien.query.filter_by(maTK=employee_account_id).first()
        if employee is None:
            raise ValueError('Tài khoản nhân viên chưa được liên kết với hồ sơ nhân viên.')

        receipt = PhieuThu.timPhieuThu(receipt_id=receipt_id)
        if receipt is None:
            raise ValueError('Không tìm thấy phiếu thu.')
        if normalize_account_value(receipt.kiemTraTrangThai()) != normalize_account_value(
            PAYMENT_PENDING_STATUS
        ):
            raise ValueError('Phiếu thu chưa có yêu cầu thanh toán cần xác nhận.')

        receipt.capNhatDaThanhToan(PAID_RECEIPT_STATUS)
        receipt.ghiNgayThu()
        _capNhatHopDongDaThanhToanKyCuoi([receipt])
        db.session.commit()
        return receipt


def xacNhanThanhToan(employee_account_id, receipt_id):
    controller = XacNhanThanhToanController()
    return controller.xacNhanThanhToan(employee_account_id, receipt_id)


def laySoNguoiToiDa():
    return QuyDinh.laySoNguoiToiDa()


def layDanhSachQuyDinh():
    return QuyDinh.query.order_by(QuyDinh.key).all()


def timQuyDinh(ma_qd):
    return db.session.get(QuyDinh, ma_qd)


def taoQuyDinh(key, value, mo_ta):
    key = (key or '').strip()
    value = (value or '').strip()
    mo_ta = (mo_ta or '').strip()
    if not key:
        raise ValueError('Tên quy định không được để trống.')
    if not value:
        raise ValueError('Giá trị quy định không được để trống.')
    if QuyDinh.query.filter_by(key=key).first() is not None:
        raise ValueError('Tên quy định đã tồn tại.')

    rule = QuyDinh(
        maQD=f'QD{uuid.uuid4().hex[:12].upper()}',
        key=key,
        value=value,
        moTa=mo_ta or None
    )
    db.session.add(rule)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể thêm quy định.') from error
    return rule


def capNhatQuyDinh(ma_qd, key, value, mo_ta):
    rule = db.session.get(QuyDinh, ma_qd)
    if rule is None:
        raise ValueError('Không tìm thấy quy định.')

    key = (key or '').strip()
    value = (value or '').strip()
    mo_ta = (mo_ta or '').strip()
    if not key:
        raise ValueError('Tên quy định không được để trống.')
    if not value:
        raise ValueError('Giá trị quy định không được để trống.')
    existing = QuyDinh.query.filter_by(key=key).first()
    if existing is not None and existing.maQD != ma_qd:
        raise ValueError('Tên quy định đã tồn tại.')

    rule.key = key
    rule.value = value
    rule.moTa = mo_ta or None
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể cập nhật quy định.') from error
    return rule


def xoaQuyDinh(ma_qd):
    rule = db.session.get(QuyDinh, ma_qd)
    if rule is None:
        raise ValueError('Không tìm thấy quy định.')
    db.session.delete(rule)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể xóa quy định.') from error


def themHopDong(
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
    if normalize_account_value(apartment.layTinhTrang()) not in AVAILABLE_APARTMENT_STATUSES:
        raise ValueError('Căn hộ không ở tình trạng trống.')

    maximum_tenants = laySoNguoiToiDa()
    if len(tenant_ids) > maximum_tenants:
        raise ValueError(f'Số người thuê không được vượt quá {maximum_tenants}.')

    customers = KhachHang.query.filter(KhachHang.maKH.in_(tenant_ids)).all()
    if len(customers) != len(tenant_ids):
        raise ValueError('Danh sách có mã khách hàng không tồn tại.')

    try:
        contract = HopDong.taoHopDong(
            nhan_vien=employee,
            can_ho=apartment,
            ngay_bat_dau=start_date,
            thoi_han_thang=duration_months,
            gia_thue=rent,
            tien_coc=deposit
        )
    except (OverflowError, ValueError) as error:
        raise ValueError('Thời hạn hợp đồng vượt quá giới hạn ngày hợp lệ.') from error
    contract.chi_tiet = ChiTietHopDong.taoChiTiet(contract, tenant_ids)
    apartment.doiTinhTrang()

    db.session.add(contract)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể lưu hợp đồng do dữ liệu liên quan đã thay đổi.') from error
    return contract


def taoHopDong(
    employee_account_id,
    apartment_id,
    tenant_ids,
    start_date,
    duration_months,
    rent,
    deposit
):
    return themHopDong(
        employee_account_id,
        apartment_id,
        tenant_ids,
        start_date,
        duration_months,
        rent,
        deposit
    )


def xacThucTaiKhoan(username, password):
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


def timTaiKhoan(account_id):
    return db.session.get(TaiKhoan, account_id)


def tenDangNhapDaTonTai(username):
    return TaiKhoan.query.filter_by(tenDangNhap=username.strip()).first() is not None


def _kiemTraThongTinHoSo(name, phone):
    name = name.strip() if name else ''
    phone = phone.strip() if phone else ''
    if not name or len(name) > 100:
        raise ValueError('Họ tên phải có từ 1 đến 100 ký tự.')
    if len(phone) > 20:
        raise ValueError('Số điện thoại không được vượt quá 20 ký tự.')
    return name, phone or None


def _capNhatTenDangNhapTaiKhoan(account, username):
    if username is None:
        return
    username = username.strip()
    if account is None:
        raise ValueError('Hồ sơ chưa liên kết với tài khoản.')
    if not username or len(username) > 50:
        raise ValueError('Tên đăng nhập phải có từ 1 đến 50 ký tự.')
    existing_account = TaiKhoan.query.filter(
        TaiKhoan.tenDangNhap == username,
        TaiKhoan.maTK != account.maTK
    ).first()
    if existing_account is not None:
        raise ValueError('Tên đăng nhập đã được sử dụng.')
    account.tenDangNhap = username


def _capNhatTrangThaiTaiKhoan(account, status):
    if status is None:
        return
    status = status.strip()
    if status not in {'HoatDong', 'NgungHoatDong'}:
        raise ValueError('Trạng thái tài khoản không hợp lệ.')
    if account is None:
        raise ValueError('Hồ sơ chưa liên kết với tài khoản.')
    account.trangThai = status


def taoKhachHang(name, phone, username, password):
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


def layDanhSachNhanVien():
    return NhanVien.query.order_by(NhanVien.hoTen).all()


def taoNhanVien(name, phone, username, password):
    name, phone = _kiemTraThongTinHoSo(name, phone)
    username = username.strip() if username else ''
    password = password.strip() if password else ''
    if not username or len(username) > 50:
        raise ValueError('Tên đăng nhập phải có từ 1 đến 50 ký tự.')
    if not password:
        raise ValueError('Mật khẩu không được để trống.')
    if tenDangNhapDaTonTai(username):
        raise ValueError('Tên đăng nhập đã tồn tại.')

    token = uuid.uuid4().hex[:12].upper()
    account = TaiKhoan(
        maTK=f'TK{token}',
        tenDangNhap=username,
        matKhau=generate_password_hash(password),
        vaiTro='NhanVien',
        trangThai='HoatDong'
    )
    employee = NhanVien(
        maNV=f'NV{token}',
        hoTen=name,
        SDT=phone,
        tai_khoan=account
    )

    db.session.add(employee)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể tạo nhân viên; tên đăng nhập có thể đã tồn tại.') from error
    return employee


def capNhatNhanVien(employee_id, name, phone, username=None, status=None):
    employee = db.session.get(NhanVien, employee_id)
    if employee is None:
        raise ValueError('Không tìm thấy nhân viên.')

    name, phone = _kiemTraThongTinHoSo(name, phone)
    _capNhatTenDangNhapTaiKhoan(employee.tai_khoan, username)
    _capNhatTrangThaiTaiKhoan(employee.tai_khoan, status)
    employee.hoTen = name
    employee.SDT = phone
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể cập nhật nhân viên; tên đăng nhập có thể đã tồn tại.') from error
    return employee


def xoaNhanVien(employee_id):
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


def capNhatKhachHang(customer_id, name, phone, username=None, status=None):
    customer = db.session.get(KhachHang, customer_id)
    if customer is None:
        raise ValueError('Không tìm thấy khách hàng.')

    name, phone = _kiemTraThongTinHoSo(name, phone)
    _capNhatTenDangNhapTaiKhoan(customer.tai_khoan, username)
    _capNhatTrangThaiTaiKhoan(customer.tai_khoan, status)
    customer.hoTen = name
    customer.SDT = phone
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể cập nhật khách hàng; tên đăng nhập có thể đã tồn tại.') from error
    return customer


def xoaKhachHang(customer_id):
    customer = db.session.get(KhachHang, customer_id)
    if customer is None:
        raise ValueError('Không tìm thấy khách hàng.')

    if customer.chi_tiet_hop_dong:
        raise ValueError('Không thể xóa khách hàng đã được ghi nhận trong hợp đồng.')

    account = customer.tai_khoan
    if account and (account.nhan_vien or account.chu_ho):
        raise ValueError('Tài khoản này còn được liên kết với vai trò khác.')
    if account:
        customer.tai_khoan = None
        db.session.flush()
    db.session.delete(customer)
    if account:
        db.session.delete(account)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể xóa khách hàng đang được dữ liệu khác tham chiếu.') from error


class ThongKeController:
    SO_NGAY_HOP_DONG_SAP_HET_HAN = 5

    def layThongKeTongQuan(self, nam=None):
        try:
            nam = int(nam or date.today().year)
        except (TypeError, ValueError) as error:
            raise ValueError('Năm báo cáo phải là số nguyên hợp lệ.') from error
        if not 1 <= nam <= 9999:
            raise ValueError('Năm báo cáo phải từ 1 đến 9999.')

        tinh_trang_can_ho = CanHo.demTinhTrang()
        layDanhSachPhieuThu()
        nhan_thang = [f'Tháng {so_thang}' for so_thang in range(1, 13)]
        doanh_thu_theo_thang = [
            PhieuThu.tongDoanhThu(f'{nam}-{so_thang:02d}')
            for so_thang in range(1, 13)
        ]
        tinh_trang_hop_dong = HopDong.demTinhTrangHan(
            self.SO_NGAY_HOP_DONG_SAP_HET_HAN
        )
        return {
            'nam': nam,
            'can_ho': {
                'nhan': [tinh_trang for tinh_trang, _ in tinh_trang_can_ho],
                'gia_tri': [so_luong for _, so_luong in tinh_trang_can_ho]
            },
            'doanh_thu': {
                'nhan': nhan_thang,
                'gia_tri': doanh_thu_theo_thang,
                'tong_nam': sum(doanh_thu_theo_thang)
            },
            'hop_dong': {
                'nhan': [tinh_trang for tinh_trang, _ in tinh_trang_hop_dong],
                'gia_tri': [so_luong for _, so_luong in tinh_trang_hop_dong],
                'so_sap_het_han': dict(tinh_trang_hop_dong).get(
                    f'Sắp hết hạn ({self.SO_NGAY_HOP_DONG_SAP_HET_HAN} ngày)',
                    0
                )
            }
        }


def layDuLieuTongQuan():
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
