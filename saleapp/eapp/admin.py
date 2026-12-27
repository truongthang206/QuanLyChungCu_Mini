import math
import uuid
from datetime import date

from flask import abort, flash, redirect, request, url_for
from flask_admin import Admin, AdminIndexView, BaseView, expose
from flask_admin.contrib.sqla import ModelView
from flask_admin.menu import MenuLink
from flask_login import current_user, logout_user
from wtforms.validators import ValidationError

from eapp import app, db, dao
from eapp.models import (
    LoaiPhi,
    QuyDinh,
    TaiKhoan,
    tao_ma_loai_phi,
)


class TrangChuQuanTri(AdminIndexView):
    def is_accessible(self) -> bool:
        return current_user.is_authenticated and current_user.la_quan_tri_vien

    def is_visible(self) -> bool:
        return False

    def inaccessible_callback(self, name, **kwargs):
        return redirect('/login?next=/admin')

    @expose('/')
    def index(self):
        return self.render('admin/index.html', stats=dao.lay_du_lieu_tong_quan())


admin = Admin(app=app, name='Chung Cư Cao Cấp', index_view=TrangChuQuanTri())
admin.add_link(MenuLink(name='Home', url='/'))


class QuanTriDaXacThuc(ModelView):
    def is_accessible(self) -> bool:
        return current_user.is_authenticated and current_user.la_quan_tri_vien


def _kiem_tra_so_khong_am(form, field):
    try:
        value = float(field.data)
    except (TypeError, ValueError) as error:
        raise ValidationError('Giá trị phải là số không âm hợp lệ.') from error
    if not math.isfinite(value) or value < 0:
        raise ValidationError('Giá trị phải là số không âm hợp lệ.')


def _kiem_tra_gia_tri_quy_dinh_loai_phi(form, field):
    fee_id = form.key.data
    if fee_id and db.session.get(LoaiPhi, fee_id) is not None:
        _kiem_tra_so_khong_am(form, field)


class QuanTriLoaiPhi(QuanTriDaXacThuc):
    column_list = ('maLoaiPhi', 'loaiPhi', 'donGia')
    form_columns = ('loaiPhi',)

    def on_model_change(self, form, model, is_created):
        if not model.maLoaiPhi:
            model.maLoaiPhi = tao_ma_loai_phi()

        rule = QuyDinh.query.filter_by(key=model.maLoaiPhi).first()
        if rule is None:
            rule = QuyDinh(
                maQD=f'QD{uuid.uuid4().hex[:12].upper()}',
                key=model.maLoaiPhi,
                value=str(model.donGia or 0),
                moTa=f'Đơn giá loại phí {model.loaiPhi}'
            )
            db.session.add(rule)

    def on_model_delete(self, model):
        rule = QuyDinh.query.filter_by(key=model.maLoaiPhi).first()
        if rule is not None:
            db.session.delete(rule)


class QuanTriQuyDinh(QuanTriDaXacThuc):
    form_args = {'value': {'validators': [_kiem_tra_gia_tri_quy_dinh_loai_phi]}}

    def on_model_change(self, form, model, is_created):
        fee = db.session.get(LoaiPhi, model.key)
        if fee is not None:
            fee.donGia = float(model.value)


class GiaoDienQuanTriXacThuc(BaseView):
    def is_accessible(self) -> bool:
        return current_user.is_authenticated and current_user.la_quan_tri_vien


class GiaoDienQuanLyCanHo(GiaoDienQuanTriXacThuc):
    @expose('/')
    def index(self):
        page_size = 3
        try:
            page = max(int(request.args.get('page', 1)), 1)
        except ValueError:
            abort(400, description='Trang phải là số nguyên dương.')

        return self.render(
            'admin/apartments.html',
            apartments=dao.lay_danh_sach_can_ho_quan_ly(page=page, page_size=page_size),
            page=page,
            pages=max(math.ceil(dao.dem_so_can_ho() / page_size), 1)
        )

    @expose('/them/', methods=['POST'])
    def them_can_ho(self):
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
        return redirect(url_for('can_ho_view.index'))

    @expose('/<ma_ch>/sua/', methods=['GET', 'POST'])
    def sua_can_ho(self, ma_ch):
        if request.method == 'GET':
            apartment = dao.tim_can_ho(ma_ch)
            if apartment is None:
                abort(404)
            return self.render('admin/apartment_edit.html', apartment=apartment)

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
            return redirect(url_for('can_ho_view.sua_can_ho', ma_ch=ma_ch))

        (f'Đã cập nhật căn hộ {apartment.maCH}.', 'success')
        return redirect(url_for('can_ho_view.index'))

    @expose('/<ma_ch>/xoa/', methods=['POST'])
    def xoa_can_ho(self, ma_ch):
        try:
            dao.xoa_can_ho(ma_ch)
        except ValueError as error:
            flash(str(error), 'error')
        else:
            flash(f'Đã xóa căn hộ {ma_ch}.', 'success')
        return redirect(url_for('can_ho_view.index'))


class GiaoDienQuanLyQuyDinh(GiaoDienQuanTriXacThuc):
    @expose('/')
    def index(self):
        return self.render(
            'admin/rules.html',
            rules=dao.lay_danh_sach_quy_dinh()
        )

    @expose('/them/', methods=['POST'])
    def them_quy_dinh(self):
        try:
            rule = dao.tao_quy_dinh(
                request.form.get('key', ''),
                request.form.get('value', ''),
                request.form.get('moTa', '')
            )
        except ValueError as error:
            flash(str(error), 'error')
        else:
            flash(f'Đã thêm quy định {rule.key}.', 'success')
        return redirect(url_for('quy_dinh_view.index'))

    @expose('/<ma_qd>/sua/', methods=['GET', 'POST'])
    def sua_quy_dinh(self, ma_qd):
        if request.method == 'GET':
            rule = dao.tim_quy_dinh(ma_qd)
            if rule is None:
                abort(404)
            return self.render('admin/rule_edit.html', rule=rule)

        try:
            rule = dao.cap_nhat_quy_dinh(
                ma_qd,
                request.form.get('key', ''),
                request.form.get('value', ''),
                request.form.get('moTa', '')
            )
        except ValueError as error:
            flash(str(error), 'error')
            return redirect(url_for('quy_dinh_view.sua_quy_dinh', ma_qd=ma_qd))

        flash(f'Đã cập nhật quy định {rule.key}.', 'success')
        return redirect(url_for('quy_dinh_view.index'))

    @expose('/<ma_qd>/xoa/', methods=['POST'])
    def xoa_quy_dinh(self, ma_qd):
        try:
            dao.xoa_quy_dinh(ma_qd)
        except ValueError as error:
            flash(str(error), 'error')
        else:
            flash(
                'Đã xóa quy định và loại phí khỏi danh sách. Lịch sử phiếu thu '
                'liên quan vẫn được giữ nguyên.',
                'success'
            )
        return redirect(url_for('quy_dinh_view.index'))


class GiaoDienQuanLyLoaiPhi(GiaoDienQuanTriXacThuc):
    @expose('/')
    def index(self):
        fee_types = dao.lay_danh_sach_loai_phi()
        fee_prices = {}
        fee_price_errors = {}
        for fee in fee_types:
            try:
                fee_prices[fee.maLoaiPhi] = dao.lay_don_gia_loai_phi(fee)
            except ValueError as error:
                fee_price_errors[fee.maLoaiPhi] = str(error)
        return self.render(
            'admin/fee_types.html',
            fee_types=fee_types,
            fee_prices=fee_prices,
            fee_price_errors=fee_price_errors
        )

    @expose('/them/', methods=['POST'])
    def them_loai_phi(self):
        try:
            fee = dao.tao_loai_phi(request.form.get('loaiPhi', ''))
        except ValueError as error:
            flash(str(error), 'error')
        else:
            flash(
                f'Đã thêm loại phí {fee.loaiPhi}. Hãy cập nhật giá trị của '
                f'Quy Định có tên {fee.maLoaiPhi}.',
                'success'
            )
        return redirect(url_for('loai_phi_view.index'))

    @expose('/<ma_loai_phi>/sua/', methods=['GET', 'POST'])
    def sua_loai_phi(self, ma_loai_phi):
        if request.method == 'GET':
            fee = dao.tim_loai_phi(ma_loai_phi)
            if fee is None:
                abort(404)
            try:
                fee_price = dao.lay_don_gia_loai_phi(fee)
            except ValueError:
                fee_price = None
            return self.render(
                'admin/fee_edit.html',
                fee=fee,
                fee_price=fee_price
            )

        try:
            fee = dao.cap_nhat_loai_phi(
                ma_loai_phi,
                request.form.get('loaiPhi', '')
            )
        except ValueError as error:
            flash(str(error), 'error')
            return redirect(url_for(
                'loai_phi_view.sua_loai_phi',
                ma_loai_phi=ma_loai_phi
            ))

        flash(f'Đã cập nhật loại phí {fee.loaiPhi}.', 'success')
        return redirect(url_for('loai_phi_view.index'))

    @expose('/<ma_loai_phi>/xoa/', methods=['POST'])
    def xoa_loai_phi(self, ma_loai_phi):
        try:
            dao.xoa_loai_phi(ma_loai_phi)
        except ValueError as error:
            flash(str(error), 'error')
        else:
            flash('Đã xóa loại phí.', 'success')
        return redirect(url_for('loai_phi_view.index'))


class GiaoDienQuanLyTaiKhoan(GiaoDienQuanTriXacThuc):
    @expose('/')
    def index(self):
        return self.hien_thi_tai_khoan()

    def hien_thi_tai_khoan(self):
        return self.render(
            'admin/accounts.html',
            accounts=TaiKhoan.query.order_by(TaiKhoan.tenDangNhap).all()
        )

    @expose('/nhan-vien/them/', methods=['post'])
    def them_nhan_vien(self):
        try:
            password = request.form.get('password', '')
            confirm = request.form.get('confirm', '')
            if password != confirm:
                raise ValueError('Mật khẩu xác nhận không khớp.')
            employee = dao.tao_nhan_vien(
                name=request.form.get('name', ''),
                phone=request.form.get('phone', ''),
                username=request.form.get('username', ''),
                password=password
            )
        except ValueError as error:
            flash(str(error), 'error')
        else:
            flash(f'Đã tạo nhân viên {employee.hoTen}.', 'success')
        return redirect(url_for('tai_khoan_view.index'))

    @expose('/nhan-vien/<employee_id>/sua/', methods=['post'])
    def sua_nhan_vien(self, employee_id):
        try:
            employee = dao.cap_nhat_nhan_vien(
                employee_id=employee_id,
                name=request.form.get('name', ''),
                phone=request.form.get('phone', ''),
                username=request.form.get('username'),
                status=request.form.get('status')
            )
        except ValueError as error:
            flash(str(error), 'error')
        else:
            flash(f'Đã cập nhật nhân viên {employee.hoTen}.', 'success')
        return redirect(url_for('tai_khoan_view.index'))

    @expose('/nhan-vien/<employee_id>/xoa/', methods=['post'])
    def xoa_nhan_vien(self, employee_id):
        try:
            dao.xoa_nhan_vien(employee_id)
        except ValueError as error:
            flash(str(error), 'error')
        else:
            flash('Đã xóa nhân viên và tài khoản đăng nhập.', 'success')
        return redirect(url_for('tai_khoan_view.index'))

    @expose('/khach-hang/<customer_id>/sua/', methods=['post'])
    def sua_khach_hang(self, customer_id):
        try:
            customer = dao.cap_nhat_khach_hang(
                customer_id=customer_id,
                name=request.form.get('name', ''),
                phone=request.form.get('phone', ''),
                username=request.form.get('username'),
                status=request.form.get('status')
            )
        except ValueError as error:
            flash(str(error), 'error')
        else:
            flash(f'Đã cập nhật khách hàng {customer.hoTen}.', 'success')
        return redirect(url_for('tai_khoan_view.index'))

    @expose('/khach-hang/<customer_id>/xoa/', methods=['post'])
    def xoa_khach_hang(self, customer_id):
        try:
            dao.xoa_khach_hang(customer_id)
        except ValueError as error:
            flash(str(error), 'error')
        else:
            flash('Đã xóa khách hàng và tài khoản đăng nhập.', 'success')
        return redirect(url_for('tai_khoan_view.index'))


class GiaoDienThongKe(GiaoDienQuanTriXacThuc):
    @expose('/')
    def index(self):
        return self.chon_nam()

    def chon_nam(self):
        nam = request.args.get('nam', str(date.today().year))
        error = None
        try:
            du_lieu_thong_ke = dao.BoDieuKhienThongKe().lay_thong_ke_tong_quan(nam)
        except ValueError as exception:
            error = str(exception)
            du_lieu_thong_ke = None
        return self.hien_thi_bao_cao(du_lieu_thong_ke, nam, error)

    def hien_thi_bao_cao(self, du_lieu_thong_ke, nam, error=None):
        return self.render(
            'admin/stats.html',
            duLieuThongKe=du_lieu_thong_ke,
            nam=nam,
            error=error
        )


class GiaoDienDangXuat(GiaoDienQuanTriXacThuc):
    @expose('/')
    def index(self):
        logout_user()
        return redirect('/login')


admin.add_view(GiaoDienQuanLyCanHo(
    name='Căn Hộ',
    endpoint='can_ho_view',
    url='can-ho'
))
admin.add_view(GiaoDienQuanLyLoaiPhi(
    name='Loại Phí',
    endpoint='loai_phi_view',
    url='loai-phi'
))
admin.add_view(GiaoDienQuanLyQuyDinh(
    name='Quy Định',
    endpoint='quy_dinh_view',
    url='quy-dinh'
))
admin.add_view(GiaoDienQuanLyTaiKhoan(
    name='Tài khoản',
    endpoint='tai_khoan_view',
    url='tai-khoan'
))
admin.add_view(GiaoDienThongKe(name='Thống kê'))
admin.add_view(GiaoDienDangXuat(name='Đăng xuất'))
