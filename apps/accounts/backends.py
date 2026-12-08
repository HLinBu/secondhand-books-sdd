from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import Permission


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

    def get_all_permissions(self, user_obj, obj=None):
        permissions = super().get_all_permissions(user_obj, obj)
        if obj is not None or not user_obj.is_active:
            return permissions
        if not getattr(user_obj, "is_admin_role", False):
            return permissions
        if not hasattr(user_obj, "_role_perm_cache"):
            user_obj._role_perm_cache = admin_role_permissions()
        return permissions | user_obj._role_perm_cache
