from datetime import date
import unicodedata
import uuid

from flask_login import UserMixin
from sqlalchemy import Column, Date, Double, ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from eapp import app, db


def normalize_account_value(value):
    normalized = unicodedata.normalize(
        'NFKD', str(value).replace('đ', 'd').replace('Đ', 'D')
    )
    normalized = normalized.encode('ascii', 'ignore').decode('ascii')
    return ''.join(character.lower() for character in normalized if character.isalnum())


def generate_fee_type_id():
    return f'LP{uuid.uuid4().hex[:18].upper()}'


class YearMonth(TypeDecorator):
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
    def is_owner(self):
        return normalize_account_value(self.vaiTro) in {'chuho', 'owner', 'admin', '1'}

    @property
    def is_employee(self):
        return normalize_account_value(self.vaiTro) in {'nhanvien', 'employee'}

    @property
    def is_customer(self):
        return normalize_account_value(self.vaiTro) in {'khachhang', 'customer'}

    @property
    def has_supported_role(self):
        return self.is_owner or self.is_employee or self.is_customer

    @property
    def is_active(self):
        return normalize_account_value(self.trangThai) in {
            'hoatdong', 'active', 'enabled', '1', 'true', 'danghoatdong'
        }

    @property
    def is_admin(self):
        return self.is_owner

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
    kyThu = Column(YearMonth, nullable=False)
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


class LoaiPhi(db.Model):
    __tablename__ = 'LoaiPhi'

    maLoaiPhi = Column(String(20), primary_key=True, default=generate_fee_type_id)
    loaiPhi = Column(String(100), nullable=False)
    donGia = Column(Double, nullable=False, default=0)

    chi_tiet = relationship('ChiTietPhieuThu', back_populates='loai_phi')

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


class HopDong(db.Model):
    __tablename__ = 'HopDong'

    maHD = Column(String(20), primary_key=True)
    dsMaNguoiThue: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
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


class CanHo(db.Model):
    __tablename__ = 'CanHo'

    maCH = Column(String(20), primary_key=True)
    dienTich = Column(Double, nullable=False)
    loaiPhong = Column(String(50), nullable=False)
    tinhTrang = Column(String(30), nullable=False)

    hop_dong = relationship('HopDong', back_populates='can_ho')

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

    maQD = Column(String(20), primary_key=True)
    key = Column(String(100), nullable=False, unique=True)
    value = Column(String(255), nullable=False)
    moTa = Column(String(255))

    def __str__(self):
        return self.key


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
