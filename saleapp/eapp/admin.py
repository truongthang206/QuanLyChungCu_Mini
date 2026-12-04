from flask import redirect
from flask_admin import Admin, AdminIndexView, BaseView, expose
from flask_admin.contrib.sqla import ModelView
from flask_login import current_user, logout_user

from eapp import app, db, dao
from eapp.models import (
    ChuHo,
    KhachHang,
    LoaiPhi,
    QuyDinh,
)


class MyAdminIndex(AdminIndexView):
    def is_accessible(self) -> bool:
        return current_user.is_authenticated and current_user.is_admin

    def inaccessible_callback(self, name, **kwargs):
        return redirect('/login?next=/admin')

    @expose('/')
    def index(self):
        return self.render('admin/index.html', stats=dao.load_overview())


admin = Admin(app=app, name='Chung Cư Cao Cấp', index_view=MyAdminIndex())


class AdminAuthenticated(ModelView):
    def is_accessible(self) -> bool:
        return current_user.is_authenticated and current_user.is_admin


class FeeTypeAdmin(AdminAuthenticated):
    column_list = ('maLoaiPhi', 'loaiPhi', 'donGia')
    form_columns = ('loaiPhi', 'donGia')


class BaseAdminAuthenticated(BaseView):
    def is_accessible(self) -> bool:
        return current_user.is_authenticated and current_user.is_admin


class StatsView(BaseAdminAuthenticated):
    @expose('/')
    def index(self):
        return self.render('admin/stats.html', stats=dao.load_overview())


class LogoutView(BaseAdminAuthenticated):
    @expose('/')
    def index(self):
        logout_user()
        return redirect('/login')


for model in (
    KhachHang,
    ChuHo,
    QuyDinh,
):
    admin.add_view(AdminAuthenticated(model, db.session))

admin.add_view(FeeTypeAdmin(LoaiPhi, db.session, name='Loại phí'))
admin.add_view(StatsView(name='Thống kê'))
admin.add_view(LogoutView(name='Đăng xuất'))
