import calendar
from datetime import date, timedelta
import unicodedata
import uuid

from flask_login import UserMixin
from sqlalchemy import Column, Date, Double, ForeignKey, String, func, or_
from sqlalchemy.orm import relationship
from sqlalchemy.types import TypeDecorator

from eapp import app, db


def chuan_hoa_gia_tri_tai_khoan(value):
    normalized = unicodedata.normalize(
        'NFKD', str(value).replace('đ', 'd').replace('Đ', 'D')
    )
    normalized = normalized.encode('ascii', 'ignore').decode('ascii')
    return ''.join(character.lower() for character in normalized if character.isalnum())


def tao_ma_loai_phi():
    return f'LP{uuid.uuid4().hex[:18].upper()}'


def tao_ma_quy_dinh():
    return f'QD{uuid.uuid4().hex[:18].upper()}'


class KieuNamThang(TypeDecorator):
    impl = String(7)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if not isinstance(value, str) or len(value) != 7:
            raise ValueError('kyThu must use YYYY-MM format.')

        try:
            parsed = date.fromisoformat(f'{value}-01')
        except ValueError as error:
            raise ValueError('kyThu must be a valid year and month in YYYY-MM format.') from error

        if parsed.strftime('%Y-%m') != value:
            raise ValueError('kyThu must use YYYY-MM format.')
        return value


class TaiKhoan(db.Model, UserMixin):
    __tablename__ = 'TaiKhoan'

    maTK = Column(String(20), primary_key=True)
    tenDangNhap = Column(String(50), nullable=False, unique=True)
    matKhau = Column(String(255), nullable=False)
    vaiTro = Column(String(30), nullable=False)
    trangThai = Column(String(30), nullable=False)

    nhan_vien = relationship('NhanVien', back_populates='tai_khoan', uselist=False)
    khach_hang = relationship('KhachHang', back_populates='tai_khoan', uselist=False)
    chu_ho = relationship('ChuHo', back_populates='tai_khoan', uselist=False)

    def get_id(self):
        return self.maTK

    @property
    def la_chu_so_huu(self):
        return chuan_hoa_gia_tri_tai_khoan(self.vaiTro) in {'chuho', 'owner', 'admin', '1'}

    @property
    def la_nhan_vien(self):
        return chuan_hoa_gia_tri_tai_khoan(self.vaiTro) in {'nhanvien', 'employee'}

    @property
    def la_khach_hang(self):
        return chuan_hoa_gia_tri_tai_khoan(self.vaiTro) in {'khachhang', 'customer'}

    @property
    def co_vai_tro_duoc_ho_tro(self):
        return self.la_chu_so_huu or self.la_nhan_vien or self.la_khach_hang

    @property
    def dang_hoat_dong(self):
        return chuan_hoa_gia_tri_tai_khoan(self.trangThai) in {
            'hoatdong', 'active', 'enabled', '1', 'true', 'danghoatdong'
        }

    @property
    def la_quan_tri_vien(self):
        return self.la_chu_so_huu

    def __str__(self):
        return self.tenDangNhap


class NhanVien(db.Model):
    __tablename__ = 'NhanVien'

    maNV = Column(String(20), primary_key=True)
    hoTen = Column(String(100), nullable=False)
    SDT = Column(String(20))
    maTK = Column(String(20), ForeignKey('TaiKhoan.maTK'), unique=True)

    tai_khoan = relationship('TaiKhoan', back_populates='nhan_vien')
    phieu_thu = relationship('PhieuThu', back_populates='nhan_vien')
    hop_dong = relationship('HopDong', back_populates='nhan_vien')

    def __str__(self):
        return self.hoTen


class PhieuThu(db.Model):
    __tablename__ = 'PhieuThu'

    maPhieuThu = Column(String(20), primary_key=True)
    kyThu = Column(KieuNamThang, nullable=False)
    tongCong = Column(Double, nullable=False, default=0)
    trangThai = Column(String(30), nullable=False)
    ngayThu = Column(Date, default=date.today)
    maNV = Column(String(20), ForeignKey('NhanVien.maNV'), nullable=False)
    maHD = Column(String(20), ForeignKey('HopDong.maHD'), nullable=False)

    nhan_vien = relationship('NhanVien', back_populates='phieu_thu')
    hop_dong = relationship('HopDong', back_populates='phieu_thu')
    chi_tiet = relationship(
        'ChiTietPhieuThu', back_populates='phieu_thu', cascade='all, delete-orphan'
    )

    @classmethod
    def kiem_tra_ton_tai(cls, ma_hd, ky_thu):
        return cls.query.filter_by(maHD=ma_hd, kyThu=ky_thu).first() is not None

    @classmethod
    def tim_phieu_thu(cls, contract_ids=None, receipt_id=None, trang_thai=None):
        if receipt_id is not None:
            return db.session.get(cls, receipt_id)

        query = cls.query
        if contract_ids is not None:
            if not contract_ids:
                return []
            query = query.filter(cls.maHD.in_(contract_ids))
        if trang_thai is not None:
            query = query.filter_by(trangThai=trang_thai)
        return query.order_by(
            cls.kyThu.desc(), cls.maPhieuThu.desc()
        ).all()

    @classmethod
    def tao_phieu_thu(
        cls, ky_thu, tong_cong, trang_thai, nhan_vien, hop_dong, chi_tiet
    ):
        return cls(
            maPhieuThu=f'PT{uuid.uuid4().hex[:12].upper()}',
            kyThu=ky_thu,
            tongCong=tong_cong,
            trangThai=trang_thai,
            nhan_vien=nhan_vien,
            hop_dong=hop_dong,
            chi_tiet=chi_tiet
        )

    def kiem_tra_trang_thai(self):
        return self.trangThai

    def cap_nhat_cho_xac_nhan(self, trang_thai):
        self.trangThai = trang_thai

    def cap_nhat_da_thanh_toan(self, trang_thai):
        self.trangThai = trang_thai

    def ghi_ngay_thu(self):
        self.ngayThu = date.today()

    @classmethod
    def _loc_doanh_thu_trong_thang(cls, thang):
        try:
            first_day = date.fromisoformat(f'{thang}-01')
        except (TypeError, ValueError) as error:
            raise ValueError('Tháng báo cáo phải có định dạng YYYY-MM hợp lệ.') from error
        if first_day.strftime('%Y-%m') != thang:
            raise ValueError('Tháng báo cáo phải có định dạng YYYY-MM hợp lệ.')

        query = cls.query.filter(
            cls.trangThai == 'Đã thanh toán',
            cls.ngayThu >= first_day
        )
        if first_day.year < date.max.year or first_day.month < 12:
            next_month_index = first_day.month % 12 + 1
            next_month_year = first_day.year + (first_day.month // 12)
            next_month = date(next_month_year, next_month_index, 1)
            query = query.filter(cls.ngayThu < next_month)
        return query

    @classmethod
    def tong_doanh_thu(cls, thang):
        total = cls._loc_doanh_thu_trong_thang(thang).with_entities(
            func.coalesce(func.sum(cls.tongCong), 0)
        ).scalar()
        return float(total or 0)


class LoaiPhi(db.Model):
    __tablename__ = 'LoaiPhi'

    maLoaiPhi = Column(String(20), primary_key=True, default=tao_ma_loai_phi)
    loaiPhi = Column(String(100), nullable=False)
    donGia = Column(Double, nullable=False, default=0)

    chi_tiet = relationship('ChiTietPhieuThu', back_populates='loai_phi')

    def lay_don_gia(self):
        return float(self.donGia)

    def __str__(self):
        return self.loaiPhi


class ChiTietPhieuThu(db.Model):
    __tablename__ = 'ChiTietPhieuThu'

    maPhieuThu = Column(
        String(20), ForeignKey('PhieuThu.maPhieuThu'), primary_key=True
    )
    maLoaiPhi = Column(String(20), ForeignKey('LoaiPhi.maLoaiPhi'), primary_key=True)
    soLuong = Column(Double, nullable=False, default=1)
    thanhTien = Column(Double, nullable=False, default=0)

    phieu_thu = relationship('PhieuThu', back_populates='chi_tiet')
    loai_phi = relationship('LoaiPhi', back_populates='chi_tiet')

    @classmethod
    def tao_chi_tiet(cls, loai_phi, so_luong, don_gia):
        return cls(
            loai_phi=loai_phi,
            soLuong=so_luong,
            thanhTien=so_luong * don_gia
        )


class HopDong(db.Model):
    __tablename__ = 'HopDong'

    maHD = Column(String(20), primary_key=True)

    ngayBatDau = Column(Date, nullable=False)
    ngayKetThuc = Column(Date)
    giaThue = Column(Double, nullable=False, default=0)
    tienCoc = Column(Double, nullable=False, default=0)
    trangThai = Column(String(30), nullable=False)
    maNV = Column(String(20), ForeignKey('NhanVien.maNV'), nullable=False)
    maCH = Column(String(20), ForeignKey('CanHo.maCH'), nullable=False)

    nhan_vien = relationship('NhanVien', back_populates='hop_dong')
    can_ho = relationship('CanHo', back_populates='hop_dong')
    phieu_thu = relationship('PhieuThu', back_populates='hop_dong')
    chi_tiet = relationship(
        'ChiTietHopDong', back_populates='hop_dong', cascade='all, delete-orphan'
    )

    @classmethod
    def tim_hop_dong(cls, ma_hd):
        return db.session.get(cls, ma_hd)

    def kiem_tra_ky_cuoi(self, ky_thu):
        if self.ngayKetThuc is None:
            return False
        return ky_thu == self.ngayKetThuc.strftime('%Y-%m')

    def ket_thuc_hop_dong(self, giai_phong_can_ho=True):
        self.trangThai = 'Đã kết thúc'
        if giai_phong_can_ho and self.can_ho is not None:
            self.can_ho.tinhTrang = 'Trống'

    @classmethod
    def lay_hd_sap_het_han(cls, so_ngay=5, ngay_hien_tai=None):
        if so_ngay < 0:
            raise ValueError('Khoảng thời gian tìm hợp đồng không hợp lệ.')


        ngay_hien_tai = ngay_hien_tai or date.today()
        ngay_gioi_han = ngay_hien_tai + timedelta(days=so_ngay)
        return cls.query.filter(
            cls.ngayKetThuc.isnot(None),
            cls.ngayKetThuc >= ngay_hien_tai,
            cls.ngayKetThuc <= ngay_gioi_han
        ).order_by(cls.ngayKetThuc, cls.maHD).all()

    @classmethod
    def dem_tinh_trang_han(cls, ngay_hien_tai=None):
        ngay_hien_tai = ngay_hien_tai or date.today()
        query = cls.query
        return [
            (
                'Còn hạn',
                query.filter(
                    or_(
                        cls.ngayKetThuc.is_(None),
                        cls.ngayKetThuc >= ngay_hien_tai
                    )
                ).count()
            ),
            (
                'Hết hạn',
                query.filter(
                    cls.ngayKetThuc.isnot(None),
                    cls.ngayKetThuc < ngay_hien_tai
                ).count()
            )
        ]

    @staticmethod
    def tinh_ngay_ket_thuc(ngay_bat_dau, thoi_han_thang):
        month_index = ngay_bat_dau.month - 1 + thoi_han_thang
        year = ngay_bat_dau.year + month_index // 12
        month = month_index % 12 + 1
        day = min(
            ngay_bat_dau.day,
            calendar.monthrange(year, month)[1]
        )
        return date(year, month, day)

    @classmethod
    def tao_hop_dong(
        cls, nhan_vien, can_ho, ngay_bat_dau, thoi_han_thang,
        gia_thue, tien_coc
    ):
        return cls(
            maHD=f'HD{uuid.uuid4().hex[:12].upper()}',
            ngayBatDau=ngay_bat_dau,
            ngayKetThuc=cls.tinh_ngay_ket_thuc(ngay_bat_dau, thoi_han_thang),
            giaThue=gia_thue,
            tienCoc=tien_coc,
            trangThai='Đang thuê',
            nhan_vien=nhan_vien,
            can_ho=can_ho
        )


class CanHo(db.Model):
    __tablename__ = 'CanHo'

    maCH = Column(String(20), primary_key=True)
    dienTich = Column(Double, nullable=False)
    loaiPhong = Column(String(50), nullable=False)
    tinhTrang = Column(String(30), nullable=False)

    hop_dong = relationship('HopDong', back_populates='can_ho')

    def lay_tinh_trang(self):
        return self.tinhTrang

    def doi_tinh_trang(self):
        self.tinhTrang = 'Đang thuê'

    def cap_nhat(self, dien_tich, loai_phong, tinh_trang):
        self.dienTich = dien_tich
        self.loaiPhong = loai_phong
        self.tinhTrang = tinh_trang

    def xoa(self):
        db.session.delete(self)

    @classmethod
    def dem_tinh_trang(cls):
        return db.session.query(
            cls.tinhTrang, func.count(cls.maCH)
        ).group_by(cls.tinhTrang).order_by(cls.tinhTrang).all()

    def __str__(self):
        return self.maCH


class KhachHang(db.Model):
    __tablename__ = 'KhachHang'

    maKH = Column(String(20), primary_key=True)
    hoTen = Column(String(100), nullable=False)
    SDT = Column(String(20))
    maTK = Column(String(20), ForeignKey('TaiKhoan.maTK'), unique=True)

    tai_khoan = relationship('TaiKhoan', back_populates='khach_hang')
    chi_tiet_hop_dong = relationship(
        'ChiTietHopDong', back_populates='khach_hang', cascade='all, delete-orphan'
    )

    def __str__(self):
        return self.hoTen


class ChiTietHopDong(db.Model):
    __tablename__ = 'ChiTietHopDong'

    maKH = Column(String(20), ForeignKey('KhachHang.maKH'), primary_key=True)
    maHD = Column(String(20), ForeignKey('HopDong.maHD'), primary_key=True)
    ngayKy = Column(Date, nullable=False, default=date.today)

    khach_hang = relationship('KhachHang', back_populates='chi_tiet_hop_dong')
    hop_dong = relationship('HopDong', back_populates='chi_tiet')

    @classmethod
    def tao_chi_tiet(cls, hop_dong, ds_nguoi_thue):
        return [
            cls(maKH=ma_kh, ngayKy=date.today(), hop_dong=hop_dong)
            for ma_kh in ds_nguoi_thue
        ]


class ChuHo(db.Model):
    __tablename__ = 'ChuHo'

    maChuHo = Column(String(20), primary_key=True)
    hoTen = Column(String(100), nullable=False)
    SDT = Column(String(20))
    maTK = Column(String(20), ForeignKey('TaiKhoan.maTK'), unique=True)

    tai_khoan = relationship('TaiKhoan', back_populates='chu_ho')

    def __str__(self):
        return self.hoTen


class QuyDinh(db.Model):
    __tablename__ = 'QuyDinh'

    maQD = Column(String(20), primary_key=True, default=tao_ma_quy_dinh)
    key = Column(String(100), nullable=False, unique=True)
    value = Column(String(255), nullable=False)
    moTa = Column(String(255))

    @classmethod
    def lay_so_nguoi_toi_da(cls):
        rule = cls.query.filter_by(key='soNguoiToiDa').first()
        if rule is None:
            raise ValueError('Chưa thiết lập số người quy định của phòng')
        try:
            maximum = int(rule.value)
        except (TypeError, ValueError) as error:
            raise ValueError('Quy định  phải là số nguyên dương.') from error
        if maximum <= 0:
            raise ValueError('Quy định soNguoiToiDa phải là số nguyên dương.')
        return maximum

    def __str__(self):
        return self.key


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
