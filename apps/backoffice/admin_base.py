"""後台畫面共用的基礎類別（US7、research R-06、R-08）。

- LoggedModelAdmin：在後台表單新增、修改、刪除資料時，除了 Django 內建的 LogEntry，
  也寫入後台操作紀錄（FR-030）。
- ServiceManagedAdmin、ViewOnlyAdmin：資料只能由 service 建立與變更的 model，
  後台表單不開放新增、修改（、刪除）。

畫面使用 django-unfold 的 ModelAdmin，樣式設定在 settings.UNFOLD。
"""

from django.contrib import admin, messages
from django.contrib.auth import get_permission_codename
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from unfold.admin import ModelAdmin

from .services import record_admin_action

DELETED_USER_LABEL = "已刪除的使用者"


def user_display(field, description):
    """產生顯示使用者欄位的方法；欄位為空（帳號已刪除）時顯示「已刪除的使用者」（Q-02）。

    用法：`seller_display = user_display("seller", "賣家")`，再把 "seller_display" 放進
    list_display 或 fields。
    """

    @admin.display(description=description, ordering=field)
    def display(self, obj):
        user = getattr(obj, field)
        return str(user) if user is not None else DELETED_USER_LABEL

    return display


class LoggedModelAdmin(ModelAdmin):
    """所有後台畫面的基礎類別：表單的新增、修改、刪除都會寫入後台操作紀錄（FR-030）。

    OP-24 至 OP-27 的動作不經過這裡的 log_*；它們的紀錄由 backoffice.operations 寫入。
    """

    def changelist_view(self, request, extra_context=None):
        # 清單頁的批次動作（包含內建的「刪除所選」）和它寫的紀錄放在同一個交易：
        # 紀錄不能修改，所以不能留下「寫了紀錄但資料沒有刪掉」的情況。
        # 新增、修改、單筆刪除的頁面，Django 本來就包在交易裡。
        with transaction.atomic():
            return super().changelist_view(request, extra_context)

    def log_addition(self, request, obj, message):
        entry = super().log_addition(request, obj, message)
        record_admin_action(request.user, obj, "在後台新增")
        return entry

    def log_change(self, request, obj, message):
        entry = super().log_change(request, obj, message)
        # 內建紀錄的說明只列出改了哪些欄位（例如「已變更 暱稱。」），不包含欄位的值
        record_admin_action(request.user, obj, f"在後台修改：{entry.get_change_message()}")
        return entry

    def log_deletions(self, request, queryset):
        # Django 在刪除之前呼叫這個方法，這時物件還在，編號可以寫進紀錄
        for obj in queryset:
            record_admin_action(request.user, obj, "在後台刪除")
        return super().log_deletions(request, queryset)

    def has_operate_permission(self, request):
        """自訂動作（下架、停權、裁決等）的權限：需要這個 model 的 change 權限。

        和 has_change_permission 分開，因為表單可以是唯讀的，動作仍然要能執行。
        用法：`@admin.action(permissions=["operate"])`。
        """
        codename = get_permission_codename("change", self.opts)
        return request.user.has_perm(f"{self.opts.app_label}.{codename}")

    def run_operation(self, request, queryset, operation, done):
        """對選取的每一筆呼叫 operation(obj, actor)，把結果顯示給管理員。

        operation 是 backoffice.operations 的函式：前置條件、交易與後台操作紀錄都在那裡
        （HW5 design review #8），這裡只把 ValidationError、PermissionDenied 轉成畫面訊息。
        某一筆被拒絕時只有那一筆不變，其他筆照常執行。
        """
        for obj in queryset:
            label = str(obj)  # 先取名稱：刪除帳號之後物件就不在了
            try:
                operation(obj, request.user)
            except ValidationError as error:
                self.message_user(request, f"{label}：{'；'.join(error.messages)}", messages.ERROR)
            except PermissionDenied as error:
                self.message_user(request, f"{label}：{error}", messages.ERROR)
            else:
                self.message_user(request, f"{label}：{done}", messages.SUCCESS)


class ServiceManagedAdmin(LoggedModelAdmin):
    """資料只能由 service 建立與變更的 model：後台可以看，表單不能新增或修改。

    例如刊登的狀態只能由 catalog.services 變更（HW5 design review #3）。
    後台表單如果開放編輯，就會跳過 service 裡的規則。
    """

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class ViewOnlyAdmin(ServiceManagedAdmin):
    """只能檢視，也不能刪除：刪除會留下不完整的交易紀錄（例如訂單沒有對應的爭議）。"""

    def has_delete_permission(self, request, obj=None):
        return False
