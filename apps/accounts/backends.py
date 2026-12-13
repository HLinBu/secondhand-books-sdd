from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied

from . import throttle


def admin_role_permissions():
    """管理員角色擁有的權限：所有 model 權限；唯讀 model 只給 view。

    唯讀 model 列在 settings.ADMIN_ROLE_VIEW_ONLY_MODELS，accounts 不需要認識其他 app。
    """
    view_only = {label.lower() for label in settings.ADMIN_ROLE_VIEW_ONLY_MODELS}
    rows = Permission.objects.values_list(
        "content_type__app_label", "content_type__model", "codename"
    )
    return {
        f"{app_label}.{codename}"
        for app_label, model, codename in rows
        if f"{app_label}.{model}" not in view_only or codename.startswith("view_")
    }


class RolePermissionBackend(ModelBackend):
    """登入驗證沿用 ModelBackend；管理員的權限由 role 推導，不另存一份（AI-10）。

    權限不存成 is_superuser 或群組成員，所以不論用 save() 還是 QuerySet.update()
    改角色，下一次查詢權限時都會跟著改變。
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        # 登入失敗太多次的 Email 暫停登入，連正確的密碼也不檢查（throttle.py）。
        # 丟出 PermissionDenied 時 Django 會直接回報登入失敗，不再試其他 backend。
        if username is not None and throttle.is_locked(username, request):
            raise PermissionDenied(throttle.LOCKED_MESSAGE)
        return super().authenticate(request, username=username, password=password, **kwargs)

    def get_all_permissions(self, user_obj, obj=None):
        permissions = super().get_all_permissions(user_obj, obj)
        if obj is not None or not user_obj.is_active:
            return permissions
        if not getattr(user_obj, "is_admin_role", False):
            return permissions
        if not hasattr(user_obj, "_role_perm_cache"):
            user_obj._role_perm_cache = admin_role_permissions()
        return permissions | user_obj._role_perm_cache
