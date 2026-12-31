import hashlib
import hmac
import math
import uuid
from dataclasses import dataclass
from datetime import date
from threading import RLock

from sqlalchemy import or_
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
    chuan_hoa_gia_tri_tai_khoan,
)
from werkzeug.security import check_password_hash, generate_password_hash


AVAILABLE_APARTMENT_STATUSES = {'trong', 'dangtrong', 'controng', 'available', 'vacant'}
ACTIVE_CONTRACT_STATUSES = {'dangthue', 'conhieuluc', 'active'}
VALID_APARTMENT_STATUSES = {'Trống', 'Đang thuê'}
UNPAID_RECEIPT_STATUS = 'Chưa thanh toán'
PAYMENT_PENDING_STATUS = 'Chờ xác nhận'
PAID_RECEIPT_STATUS = 'Đã thanh toán'

_yeu_cau_thue_tam = {}
_yeu_cau_thue_lock = RLock()


@dataclass
class YeuCauThueTam:
    maYC: str
    maKH: str
    maCH: str
    soNguoi: int
    ngayYeuCau: date
    trangThai: str
    tenKhachHang: str


def lay_danh_sach_can_ho(kw=None, page=1):
    dong_bo_trang_thai_hop_dong_het_han()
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


def dem_so_can_ho(kw=None):
    query = CanHo.query
    if kw:
        query = query.filter(
            CanHo.maCH.contains(kw)
            | CanHo.loaiPhong.contains(kw)
            | CanHo.tinhTrang.contains(kw)
        )
    return query.count()


def lay_danh_sach_can_ho_quan_ly(page=None, page_size=3):
    dong_bo_trang_thai_hop_dong_het_han()
    query = CanHo.query.order_by(CanHo.maCH)
    if page is None:
        return query.all()

    start = max(page - 1, 0) * page_size
    return query.slice(start, start + page_size).all()


def tim_can_ho(ma_ch):
    return db.session.get(CanHo, ma_ch)


def _kiem_tra_thong_tin_can_ho(ma_ch, area, room_type, status):
    ma_ch = ma_ch.strip() if isinstance(ma_ch, str) else ''
    room_type = room_type.strip() if isinstance(room_type, str) else ''
    status = status.strip() if isinstance(status, str) else ''

    if not ma_ch or len(ma_ch) > 20:
        raise ValueError('Mã căn hộ phải có từ 1 đến 20 ký tự.')
    if not room_type or len(room_type) > 50:
        raise ValueError('Loại phòng phải có từ 1 đến 50 ký tự.')
    if not status or len(status) > 30:
        raise ValueError('Tình trạng phải có từ 1 đến 30 ký tự.')
    if status not in VALID_APARTMENT_STATUSES:
        raise ValueError('Tình trạng căn hộ phải là Trống hoặc Đang thuê.')
    try:
        area = float(area)
    except (TypeError, ValueError) as error:
        raise ValueError('Diện tích phải là số hợp lệ.') from error
    if not math.isfinite(area) or area <= 0:
        raise ValueError('Diện tích phải lớn hơn 0.')
    return ma_ch, area, room_type, status


def kiem_tra_trung_ma(ma_ch):
    return db.session.get(CanHo, ma_ch) is not None


def tao_can_ho(ma_ch, area, room_type, status):
    ma_ch, area, room_type, status = _kiem_tra_thong_tin_can_ho(
        ma_ch, area, room_type, status
    )
    if kiem_tra_trung_ma(ma_ch):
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


def cap_nhat_can_ho(ma_ch, area, room_type, status, new_ma_ch=None):
    apartment = db.session.get(CanHo, ma_ch)
    if apartment is None:
        raise ValueError('Không tìm thấy căn hộ.')

    new_ma_ch = ma_ch if new_ma_ch is None else new_ma_ch
    new_ma_ch, area, room_type, status = _kiem_tra_thong_tin_can_ho(
        new_ma_ch, area, room_type, status
    )

    if new_ma_ch != ma_ch and kiem_tra_trung_ma(new_ma_ch):
        raise ValueError('Mã căn hộ đã tồn tại.')

    if new_ma_ch != ma_ch:
        for hop_dong in apartment.hop_dong:
            hop_dong.maCH = new_ma_ch
        apartment.maCH = new_ma_ch

    apartment.cap_nhat(area, room_type, status)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể cập nhật; mã căn hộ có thể đã tồn tại.') from error
    return apartment


def xoa_can_ho(ma_ch):
    apartment = db.session.get(CanHo, ma_ch)
    if apartment is None:
        raise ValueError('Không tìm thấy căn hộ.')

    dong_bo_trang_thai_hop_dong_het_han()
    if chuan_hoa_gia_tri_tai_khoan(apartment.lay_tinh_trang()) == 'dangthue':
        raise ValueError('Không thể xóa căn hộ đang thuê.')

    if apartment.hop_dong:
        raise ValueError('Không thể xóa căn hộ đã được ghi nhận trong hợp đồng.')

    apartment.xoa()
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể xóa căn hộ đang được dữ liệu khác tham chiếu.') from error


def lay_can_ho_trong():
    dong_bo_trang_thai_hop_dong_het_han()
    return [
        apartment
        for apartment in CanHo.query.order_by(CanHo.maCH).all()
        if chuan_hoa_gia_tri_tai_khoan(apartment.tinhTrang) in AVAILABLE_APARTMENT_STATUSES
    ]


def kiem_tra_lua_chon_dat_can_ho(apartment_id, tenant_count):
    dong_bo_trang_thai_hop_dong_het_han()
    apartment = tim_can_ho(apartment_id)
    if apartment is None:
        raise ValueError('Không tìm thấy căn hộ.')
    if chuan_hoa_gia_tri_tai_khoan(apartment.tinhTrang) not in AVAILABLE_APARTMENT_STATUSES:
        raise ValueError('Căn hộ không còn trống.')

    try:
        tenant_count = int(tenant_count)
    except (TypeError, ValueError) as error:
        raise ValueError('Số người thuê phải là số nguyên dương.') from error
    if tenant_count <= 0:
        raise ValueError('Số người thuê phải là số nguyên dương.')

    maximum = lay_so_nguoi_toi_da()
    if tenant_count > maximum:
        raise ValueError(f'Số người thuê không được vượt quá {maximum}.')
    return apartment


def gui_yeu_cau_thue(account_id, apartment_id, tenant_count):
    customer = KhachHang.query.filter_by(maTK=account_id).first()
    if customer is None:
        raise ValueError('Tài khoản khách hàng chưa được liên kết với hồ sơ khách hàng.')

    apartment = kiem_tra_lua_chon_dat_can_ho(apartment_id, tenant_count)
    tenant_count = int(tenant_count)
    rental_request = YeuCauThueTam(
        maYC=f'YC{uuid.uuid4().hex[:12].upper()}',
        maKH=customer.maKH,
        maCH=apartment.maCH,
        soNguoi=tenant_count,
        ngayYeuCau=date.today(),
        trangThai='Chờ tiếp nhận',
        tenKhachHang=customer.hoTen
    )

    with _yeu_cau_thue_lock:
        if any(
            request.maKH == customer.maKH
            and request.maCH == apartment.maCH
            and request.trangThai == 'Chờ tiếp nhận'
            for request in _yeu_cau_thue_tam.values()
        ):
            raise ValueError(
                'Bạn đã gửi yêu cầu thuê căn hộ này và đang chờ nhân viên tiếp nhận.'
            )
        _yeu_cau_thue_tam[rental_request.maYC] = rental_request

    return rental_request


def lay_danh_sach_yeu_cau_thue():
    with _yeu_cau_thue_lock:
        requests = [
            request for request in _yeu_cau_thue_tam.values()
            if request.trangThai == 'Chờ tiếp nhận'
        ]
    return sorted(
        requests,
        key=lambda request: (request.ngayYeuCau, request.maYC),
        reverse=True
    )


def tu_choi_yeu_cau_thue(request_id):
    with _yeu_cau_thue_lock:
        rental_request = _yeu_cau_thue_tam.get(request_id)
        if rental_request is None or rental_request.trangThai != 'Chờ tiếp nhận':
            raise ValueError('Không tìm thấy yêu cầu thuê đang chờ tiếp nhận.')
        rental_request.trangThai = 'Đã từ chối'


def tiep_nhan_yeu_cau_thue(
    request_id,
    employee_account_id,
    start_date,
    duration_months,
    rent,
    deposit
):
    with _yeu_cau_thue_lock:
        rental_request = _yeu_cau_thue_tam.get(request_id)
        if rental_request is None or rental_request.trangThai != 'Chờ tiếp nhận':
            raise ValueError('Không tìm thấy yêu cầu thuê đang chờ tiếp nhận.')

        contract = them_hop_dong(
            employee_account_id=employee_account_id,
            apartment_id=rental_request.maCH,
            tenant_ids=[rental_request.maKH],
            start_date=start_date,
            duration_months=duration_months,
            rent=rent,
            deposit=deposit
        )
        rental_request.trangThai = 'Đã tiếp nhận'
        for other_request in _yeu_cau_thue_tam.values():
            if (
                other_request.maCH == rental_request.maCH
                and other_request.trangThai == 'Chờ tiếp nhận'
            ):
                other_request.trangThai = 'Căn hộ đã được cho thuê'
        return contract


def lay_yeu_cau_thue_cua_khach_hang(account_id):
    customer = KhachHang.query.filter_by(maTK=account_id).first()
    if customer is None:
        raise ValueError('Tài khoản khách hàng chưa được liên kết với hồ sơ khách hàng.')
    with _yeu_cau_thue_lock:
        requests = [
            request for request in _yeu_cau_thue_tam.values()
            if request.maKH == customer.maKH
        ]
    return sorted(
        requests,
        key=lambda request: (request.ngayYeuCau, request.maYC),
        reverse=True
    )


def lay_danh_sach_khach_hang():
    return KhachHang.query.order_by(KhachHang.hoTen).all()


def lay_danh_sach_hop_dong():
    dong_bo_trang_thai_hop_dong_het_han()
    return HopDong.query.order_by(HopDong.ngayBatDau.desc()).all()


def lay_hop_dong_den_han_thu(ngay_hien_tai=None):
    ngay_hien_tai = ngay_hien_tai or date.today()
    dong_bo_trang_thai_hop_dong_het_han(ngay_hien_tai)

    hop_dongs = HopDong.query.filter(
        HopDong.ngayBatDau <= ngay_hien_tai,
        or_(
            HopDong.ngayKetThuc.is_(None),
            HopDong.ngayKetThuc >= ngay_hien_tai
        )
    ).order_by(HopDong.ngayBatDau, HopDong.maHD).all()

    hop_dong_den_han = []
    for hop_dong in hop_dongs:
        trang_thai = chuan_hoa_gia_tri_tai_khoan(hop_dong.trangThai)
        la_hop_dong_het_han_hom_nay = (
            trang_thai == 'hethan'
            and hop_dong.ngayKetThuc == ngay_hien_tai
        )
        if (
            trang_thai not in ACTIVE_CONTRACT_STATUSES
            and not la_hop_dong_het_han_hom_nay
        ):
            continue

        so_thang_da_thue = (
            (ngay_hien_tai.year - hop_dong.ngayBatDau.year) * 12
            + ngay_hien_tai.month - hop_dong.ngayBatDau.month
        )
        if so_thang_da_thue <= 0:
            continue
        ngay_den_han = HopDong.tinh_ngay_ket_thuc(
            hop_dong.ngayBatDau, so_thang_da_thue
        )
        if ngay_den_han == ngay_hien_tai:
            hop_dong_den_han.append(hop_dong)

    if not hop_dong_den_han:
        return []

    ky_thu = ngay_hien_tai.strftime('%Y-%m')
    phieu_thu_theo_hop_dong = {
        phieu_thu.maHD: phieu_thu
        for phieu_thu in PhieuThu.query.filter(
            PhieuThu.maHD.in_([hop_dong.maHD for hop_dong in hop_dong_den_han]),
            PhieuThu.kyThu == ky_thu
        ).all()
    }

    return [
        (hop_dong, phieu_thu_theo_hop_dong.get(hop_dong.maHD))
        for hop_dong in hop_dong_den_han
        if (
            hop_dong.maHD not in phieu_thu_theo_hop_dong
            or chuan_hoa_gia_tri_tai_khoan(
                phieu_thu_theo_hop_dong[hop_dong.maHD].trangThai
            ) != chuan_hoa_gia_tri_tai_khoan(PAID_RECEIPT_STATUS)
        )
    ]


def lay_danh_sach_loai_phi():
    return LoaiPhi.query.order_by(LoaiPhi.loaiPhi).all()


def lay_don_gia_loai_phi(fee):
    rule = QuyDinh.query.filter_by(key=fee.maLoaiPhi).first()
    if rule is None:
        raise ValueError(
            f'Chưa cấu hình Quy Định đơn giá cho loại phí {fee.loaiPhi}.'
        )
    try:
        price = float(rule.value)
    except (TypeError, ValueError) as error:
        raise ValueError(
            f'Đơn giá trong Quy Định của loại phí {fee.loaiPhi} không hợp lệ.'
        ) from error
    if not math.isfinite(price) or price < 0:
        raise ValueError(
            f'Đơn giá trong Quy Định của loại phí {fee.loaiPhi} không hợp lệ.'
        )
    return price


def tim_loai_phi(ma_loai_phi):
    return LoaiPhi.query.filter_by(maLoaiPhi=ma_loai_phi).first()


def tao_loai_phi(name):
    name = (name or '').strip()
    if not name:
        raise ValueError('Tên loại phí không được để trống.')

    fee = LoaiPhi(
        maLoaiPhi=f'LP{uuid.uuid4().hex[:18].upper()}',
        loaiPhi=name,
        donGia=0
    )
    rule = QuyDinh(
        maQD=f'QD{uuid.uuid4().hex[:12].upper()}',
        key=fee.maLoaiPhi,
        value='0',
        moTa=f'Đơn giá loại phí {name}'
    )
    db.session.add_all((fee, rule))
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể thêm loại phí.') from error
    return fee


def cap_nhat_loai_phi(ma_loai_phi, name):
    fee = db.session.get(LoaiPhi, ma_loai_phi)
    if fee is None:
        raise ValueError('Không tìm thấy loại phí.')

    name = (name or '').strip()
    if not name:
        raise ValueError('Tên loại phí không được để trống.')

    fee.loaiPhi = name
    rule = QuyDinh.query.filter_by(key=fee.maLoaiPhi).first()
    if rule is None:
        db.session.add(QuyDinh(
            maQD=f'QD{uuid.uuid4().hex[:12].upper()}',
            key=fee.maLoaiPhi,
            value=str(fee.donGia),
            moTa=f'Đơn giá loại phí {name}'
        ))

    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể cập nhật loại phí.') from error
    return fee


def _kiem_tra_gia_tri_don_gia(value, fee_name):
    try:
        price = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(
            f'Đơn giá của loại phí {fee_name} phải là số không âm hợp lệ.'
        ) from error
    if not math.isfinite(price) or price < 0:
        raise ValueError(
            f'Đơn giá của loại phí {fee_name} phải là số không âm hợp lệ.'
        )
    return price


def xoa_loai_phi(ma_loai_phi):
    fee = db.session.get(LoaiPhi, ma_loai_phi)
    if fee is None:
        raise ValueError('Không tìm thấy loại phí.')

    da_duoc_dung_trong_phieu_thu = (
        ChiTietPhieuThu.query.filter_by(maLoaiPhi=ma_loai_phi).first() is not None
    )
    if da_duoc_dung_trong_phieu_thu:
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


def _ten_loai_phi_trong_thong_bao(loai_phi):
    ten_loai_phi = {
        'dien': 'Điện',
        'nuoc': 'Nước',
        'dichvu': 'Dịch vụ',
    }
    return ten_loai_phi.get(
        chuan_hoa_gia_tri_tai_khoan(loai_phi),
        loai_phi
    )


def _dong_bo_tong_cong_phieu_thu(receipts):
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


def dong_bo_trang_thai_hop_dong_het_han(ngay_hien_tai=None):
    ngay_hien_tai = ngay_hien_tai or date.today()
    ds_hop_dong_het_han = HopDong.query.filter(
        HopDong.ngayKetThuc.isnot(None),
        HopDong.ngayKetThuc <= ngay_hien_tai
    ).all()
    da_cap_nhat = False

    for hop_dong in ds_hop_dong_het_han:
        if chuan_hoa_gia_tri_tai_khoan(hop_dong.trangThai) in ACTIVE_CONTRACT_STATUSES:
            hop_dong.trangThai = 'Hết hạn'
            da_cap_nhat = True

    for hop_dong in ds_hop_dong_het_han:
        can_ho = hop_dong.can_ho
        if (
            can_ho is not None
            and chuan_hoa_gia_tri_tai_khoan(can_ho.tinhTrang) == 'dangthue'
            and not any(
                hop_dong_khac.maHD != hop_dong.maHD
                and chuan_hoa_gia_tri_tai_khoan(hop_dong_khac.trangThai)
                in ACTIVE_CONTRACT_STATUSES
                for hop_dong_khac in can_ho.hop_dong
            )
        ):
            can_ho.tinhTrang = 'Trống'
            da_cap_nhat = True

    if da_cap_nhat:
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            raise
    return da_cap_nhat


def lay_danh_sach_phieu_thu():
    dong_bo_trang_thai_hop_dong_het_han()
    receipts = PhieuThu.tim_phieu_thu()
    receipts = _dong_bo_tong_cong_phieu_thu(receipts)
    return receipts


def _lay_ma_hop_dong_khach_hang(account_id):
    customer = KhachHang.query.filter_by(maTK=account_id).first()
    if customer is None:
        raise ValueError('Tài khoản khách hàng chưa được liên kết với hồ sơ khách hàng.')

    contract_ids = {
        detail.maHD
        for detail in ChiTietHopDong.query.filter_by(maKH=customer.maKH).all()
    }
    return contract_ids


def lay_hop_dong_cua_khach_hang(account_id):
    dong_bo_trang_thai_hop_dong_het_han()
    contract_ids = _lay_ma_hop_dong_khach_hang(account_id)
    if not contract_ids:
        return []
    return HopDong.query.filter(
        HopDong.maHD.in_(contract_ids)
    ).order_by(HopDong.ngayBatDau.desc(), HopDong.maHD).all()


def lay_danh_sach(account_id):
    dong_bo_trang_thai_hop_dong_het_han()
    contract_ids = _lay_ma_hop_dong_khach_hang(account_id)
    if not contract_ids:
        return []
    receipts = PhieuThu.tim_phieu_thu(contract_ids=contract_ids)
    return _dong_bo_tong_cong_phieu_thu(receipts)


def dem_hoa_don_chua_thanh_toan(account_id):
    contract_ids = _lay_ma_hop_dong_khach_hang(account_id)
    if not contract_ids:
        return 0

    receipt_statuses = PhieuThu.query.filter(
        PhieuThu.maHD.in_(contract_ids)
    ).with_entities(PhieuThu.trangThai).all()
    paid_status = chuan_hoa_gia_tri_tai_khoan(PAID_RECEIPT_STATUS)
    return sum(
        chuan_hoa_gia_tri_tai_khoan(status) != paid_status
        for (status,) in receipt_statuses
    )


def lay_phieu_thu_khach_hang(account_id):
    return lay_danh_sach(account_id)


def lay_thong_tin(contract_id, billing_period):
    dong_bo_trang_thai_hop_dong_het_han()
    contract = HopDong.tim_hop_dong(contract_id)
    if contract is None:
        raise ValueError('Không tìm thấy hợp đồng.')
    try:
        parsed_period = date.fromisoformat(f'{billing_period}-01')
    except (TypeError, ValueError) as error:
        raise ValueError('Kỳ thu phải có định dạng YYYY-MM hợp lệ.') from error
    if parsed_period.strftime('%Y-%m') != billing_period:
        raise ValueError('Kỳ thu phải có định dạng YYYY-MM hợp lệ.')

    if PhieuThu.kiem_tra_ton_tai(contract_id, billing_period):
        raise ValueError('Hợp đồng đã có phiếu thu cho kỳ này.')

    if contract.ngayBatDau > date.today():
        raise ValueError('Hợp đồng chưa đến ngày bắt đầu.')
    if billing_period <= contract.ngayBatDau.strftime('%Y-%m'):
        raise ValueError('Kỳ thu đầu tiên phải từ tháng tiếp theo ngày bắt đầu hợp đồng.')
    if (
        contract.ngayKetThuc is not None
        and billing_period > contract.ngayKetThuc.strftime('%Y-%m')
    ):
        raise ValueError('Kỳ thu nằm ngoài thời hạn hợp đồng.')

    so_thang_da_thue = (
        (parsed_period.year - contract.ngayBatDau.year) * 12
        + parsed_period.month - contract.ngayBatDau.month
    )
    ngay_den_han = HopDong.tinh_ngay_ket_thuc(
        contract.ngayBatDau, so_thang_da_thue
    )
    if ngay_den_han > date.today():
        raise ValueError('Chưa đến ngày thu của kỳ này.')
    return contract


def tinh_tong_cong(rent, details):
    total = rent
    for detail in details:
        total += detail.thanhTien
    if not math.isfinite(total):
        raise ValueError('Tổng phiếu thu vượt quá giới hạn.')
    return total


def lap_phieu_thu(employee_account_id, contract_id, billing_period, quantities):
    contract = lay_thong_tin(contract_id, billing_period)

    employee = NhanVien.query.filter_by(maTK=employee_account_id).first()
    if employee is None:
        raise ValueError('Tài khoản nhân viên chưa được liên kết với hồ sơ nhân viên.')

    fee_types = lay_danh_sach_loai_phi()
    try:
        rent = float(contract.giaThue)
    except (TypeError, ValueError) as error:
        raise ValueError('Giá thuê của hợp đồng không hợp lệ.') from error
    if not math.isfinite(rent) or rent <= 0:
        raise ValueError('Giá thuê của hợp đồng phải là số dương hợp lệ.')

    details = []
    total = rent
    for fee in fee_types:
        fee_name = _ten_loai_phi_trong_thong_bao(fee.loaiPhi)
        try:
            quantity = float(quantities.get(fee.maLoaiPhi, 0) or 0)
        except (TypeError, ValueError) as error:
            raise ValueError(f'Số lượng {fee_name} không hợp lệ.') from error
        if not math.isfinite(quantity) or quantity < 0:
            raise ValueError(f'Số lượng {fee_name} phải là số không âm hợp lệ.')
        if quantity == 0:
            continue

        try:
            unit_price = lay_don_gia_loai_phi(fee)
        except ValueError as error:
            raise ValueError(f'Không thể tính {fee_name}: {error}') from error

        detail = ChiTietPhieuThu.tao_chi_tiet(fee, quantity, unit_price)
        if not math.isfinite(detail.thanhTien):
            raise ValueError(f'Thành tiền của {fee_name} vượt quá giới hạn.')
        details.append(detail)

    total = tinh_tong_cong(rent, details)

    receipt = PhieuThu.tao_phieu_thu(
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


def tao_phieu_thu(employee_account_id, contract_id, billing_period, quantities):
    return lap_phieu_thu(employee_account_id, contract_id, billing_period, quantities)


def thanh_toan(account_id, receipt_id):
    contract_ids = _lay_ma_hop_dong_khach_hang(account_id)
    receipt = next(
        (
            candidate
            for candidate in PhieuThu.tim_phieu_thu(contract_ids=contract_ids)
            if candidate.maPhieuThu == receipt_id
        ),
        None
    )
    if receipt is None:
        raise ValueError('Không tìm thấy phiếu thu của khách hàng này.')
    if chuan_hoa_gia_tri_tai_khoan(receipt.kiem_tra_trang_thai()) != chuan_hoa_gia_tri_tai_khoan(
        UNPAID_RECEIPT_STATUS
    ):
        raise ValueError('Phiếu thu không ở trạng thái có thể yêu cầu thanh toán.')

    receipt.cap_nhat_cho_xac_nhan(PAYMENT_PENDING_STATUS)
    db.session.commit()
    return receipt


def gui_yeu_cau_thanh_toan(account_id, receipt_id):
    return thanh_toan(account_id, receipt_id)


class BoDieuKhienXacNhanThanhToan:
    def lay_thong_tin(self, employee_account_id):
        employee = NhanVien.query.filter_by(maTK=employee_account_id).first()
        if employee is None:
            raise ValueError('Tài khoản nhân viên chưa được liên kết với hồ sơ nhân viên.')
        return lay_danh_sach_phieu_thu()

    def xac_nhan_thanh_toan(self, employee_account_id, receipt_id):
        employee = NhanVien.query.filter_by(maTK=employee_account_id).first()
        if employee is None:
            raise ValueError('Tài khoản nhân viên chưa được liên kết với hồ sơ nhân viên.')

        receipt = PhieuThu.tim_phieu_thu(receipt_id=receipt_id)
        if receipt is None:
            raise ValueError('Không tìm thấy phiếu thu.')
        if chuan_hoa_gia_tri_tai_khoan(receipt.kiem_tra_trang_thai()) != chuan_hoa_gia_tri_tai_khoan(
            PAYMENT_PENDING_STATUS
        ):
            raise ValueError('Phiếu thu chưa có yêu cầu thanh toán cần xác nhận.')

        receipt.cap_nhat_da_thanh_toan(PAID_RECEIPT_STATUS)
        receipt.ghi_ngay_thu()
        db.session.commit()
        dong_bo_trang_thai_hop_dong_het_han()
        return receipt


def xac_nhan_thanh_toan(employee_account_id, receipt_id):
    controller = BoDieuKhienXacNhanThanhToan()
    return controller.xac_nhan_thanh_toan(employee_account_id, receipt_id)


def lay_so_nguoi_toi_da():
    return QuyDinh.lay_so_nguoi_toi_da()


def lay_danh_sach_quy_dinh():
    return QuyDinh.query.order_by(QuyDinh.key).all()


def tim_quy_dinh(ma_qd):
    return db.session.get(QuyDinh, ma_qd)


def tao_quy_dinh(key, value, mo_ta):
    key = (key or '').strip()
    value = (value or '').strip()
    mo_ta = (mo_ta or '').strip()
    if not key:
        raise ValueError('Tên quy định không được để trống.')
    if not value:
        raise ValueError('Giá trị quy định không được để trống.')
    if QuyDinh.query.filter_by(key=key).first() is not None:
        raise ValueError('Tên quy định đã tồn tại.')

    fee = db.session.get(LoaiPhi, key)
    if fee is not None:
        value = str(_kiem_tra_gia_tri_don_gia(value, fee.loaiPhi))

    rule = QuyDinh(
        maQD=f'QD{uuid.uuid4().hex[:12].upper()}',
        key=key,
        value=value,
        moTa=mo_ta or None
    )
    db.session.add(rule)
    if fee is not None:
        fee.donGia = float(value)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể thêm quy định.') from error
    return rule


def cap_nhat_quy_dinh(ma_qd, key, value, mo_ta):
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

    linked_fee = db.session.get(LoaiPhi, rule.key)
    if linked_fee is not None and key != rule.key:
        raise ValueError(
            'Không thể đổi tên quy định đang được dùng làm đơn giá loại phí.'
        )
    fee = db.session.get(LoaiPhi, key)
    if fee is not None:
        value = str(_kiem_tra_gia_tri_don_gia(value, fee.loaiPhi))

    rule.key = key
    rule.value = value
    rule.moTa = mo_ta or None
    if fee is not None:
        fee.donGia = float(value)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể cập nhật quy định.') from error
    return rule


def xoa_quy_dinh(ma_qd):
    rule = db.session.get(QuyDinh, ma_qd)
    if rule is None:
        raise ValueError('Không tìm thấy quy định.')
    fee = db.session.get(LoaiPhi, rule.key)
    if fee is not None:
        xoa_loai_phi(fee.maLoaiPhi)
        return
    db.session.delete(rule)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể xóa quy định.') from error


def them_hop_dong(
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
    if chuan_hoa_gia_tri_tai_khoan(apartment.lay_tinh_trang()) not in AVAILABLE_APARTMENT_STATUSES:
        raise ValueError('Căn hộ không ở tình trạng trống.')

    maximum_tenants = lay_so_nguoi_toi_da()
    if len(tenant_ids) > maximum_tenants:
        raise ValueError(f'Số người thuê không được vượt quá {maximum_tenants}.')

    customers = KhachHang.query.filter(KhachHang.maKH.in_(tenant_ids)).all()
    if len(customers) != len(tenant_ids):
        raise ValueError('Danh sách có mã khách hàng không tồn tại.')

    try:
        contract = HopDong.tao_hop_dong(
            nhan_vien=employee,
            can_ho=apartment,
            ngay_bat_dau=start_date,
            thoi_han_thang=duration_months,
            gia_thue=rent,
            tien_coc=deposit
        )
    except (OverflowError, ValueError) as error:
        raise ValueError('Thời hạn hợp đồng vượt quá giới hạn ngày hợp lệ.') from error
    contract.chi_tiet = ChiTietHopDong.tao_chi_tiet(contract, tenant_ids)
    apartment.doi_tinh_trang()

    db.session.add(contract)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể lưu hợp đồng do dữ liệu liên quan đã thay đổi.') from error
    return contract


def tao_hop_dong(
    employee_account_id,
    apartment_id,
    tenant_ids,
    start_date,
    duration_months,
    rent,
    deposit
):
    return them_hop_dong(
        employee_account_id,
        apartment_id,
        tenant_ids,
        start_date,
        duration_months,
        rent,
        deposit
    )


def xac_thuc_tai_khoan(username, password):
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


def tim_tai_khoan(account_id):
    return db.session.get(TaiKhoan, account_id)


def ten_dang_nhap_da_ton_tai(username):
    return TaiKhoan.query.filter_by(tenDangNhap=username.strip()).first() is not None


def _kiem_tra_thong_tin_ho_so(name, phone):
    name = name.strip() if name else ''
    phone = phone.strip() if phone else ''
    if not name or len(name) > 100:
        raise ValueError('Họ tên phải có từ 1 đến 100 ký tự.')
    if len(phone) > 20:
        raise ValueError('Số điện thoại không được vượt quá 20 ký tự.')
    return name, phone or None


def _cap_nhat_ten_dang_nhap_tai_khoan(account, username):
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


def _cap_nhat_trang_thai_tai_khoan(account, status):
    if status is None:
        return
    status = status.strip()
    if status not in {'HoatDong', 'NgungHoatDong'}:
        raise ValueError('Trạng thái tài khoản không hợp lệ.')
    if account is None:
        raise ValueError('Hồ sơ chưa liên kết với tài khoản.')
    account.trangThai = status


def tao_khach_hang(name, phone, username, password):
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


def lay_danh_sach_nhan_vien():
    return NhanVien.query.order_by(NhanVien.hoTen).all()


def tao_nhan_vien(name, phone, username, password):
    name, phone = _kiem_tra_thong_tin_ho_so(name, phone)
    username = username.strip() if username else ''
    password = password.strip() if password else ''
    if not username or len(username) > 50:
        raise ValueError('Tên đăng nhập phải có từ 1 đến 50 ký tự.')
    if not password:
        raise ValueError('Mật khẩu không được để trống.')
    if ten_dang_nhap_da_ton_tai(username):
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


def cap_nhat_nhan_vien(employee_id, name, phone, username=None, status=None):
    employee = db.session.get(NhanVien, employee_id)
    if employee is None:
        raise ValueError('Không tìm thấy nhân viên.')

    name, phone = _kiem_tra_thong_tin_ho_so(name, phone)
    _cap_nhat_ten_dang_nhap_tai_khoan(employee.tai_khoan, username)
    _cap_nhat_trang_thai_tai_khoan(employee.tai_khoan, status)
    employee.hoTen = name
    employee.SDT = phone
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể cập nhật nhân viên; tên đăng nhập có thể đã tồn tại.') from error
    return employee


def xoa_nhan_vien(employee_id):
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


def cap_nhat_khach_hang(customer_id, name, phone, username=None, status=None):
    customer = db.session.get(KhachHang, customer_id)
    if customer is None:
        raise ValueError('Không tìm thấy khách hàng.')

    name, phone = _kiem_tra_thong_tin_ho_so(name, phone)
    _cap_nhat_ten_dang_nhap_tai_khoan(customer.tai_khoan, username)
    _cap_nhat_trang_thai_tai_khoan(customer.tai_khoan, status)
    customer.hoTen = name
    customer.SDT = phone
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError('Không thể cập nhật khách hàng; tên đăng nhập có thể đã tồn tại.') from error
    return customer


def xoa_khach_hang(customer_id):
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


class BoDieuKhienThongKe:
    def lay_thong_ke_tong_quan(self, nam=None):
        try:
            nam = int(nam or date.today().year)
        except (TypeError, ValueError) as error:
            raise ValueError('Năm báo cáo phải là số nguyên hợp lệ.') from error
        if not 1 <= nam <= 9999:
            raise ValueError('Năm báo cáo phải từ 1 đến 9999.')

        tinh_trang_can_ho = CanHo.dem_tinh_trang()
        lay_danh_sach_phieu_thu()
        nhan_thang = [f'Tháng {so_thang}' for so_thang in range(1, 13)]
        doanh_thu_theo_thang = [
            PhieuThu.tong_doanh_thu(f'{nam}-{so_thang:02d}')
            for so_thang in range(1, 13)
        ]
        tinh_trang_hop_dong = HopDong.dem_tinh_trang_han()

        print(tinh_trang_hop_dong)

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
                'gia_tri': [so_luong for _, so_luong in tinh_trang_hop_dong]
            }
        }


def lay_du_lieu_tong_quan():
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
