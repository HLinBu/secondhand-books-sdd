"""管理員的操作（OP-24 至 OP-27）。

每個函式都帶 actor，檢查 actor 是管理員，並在同一個交易內寫入後台操作紀錄，
所以不管從 admin 畫面、管理指令還是測試呼叫，規則和紀錄都一樣（HW5 design review #8）。
admin action 只需要：取得選取的物件、呼叫這裡的函式、把 ValidationError 顯示給管理員。

backoffice 依賴 accounts、catalog、orders；這三個 app 不依賴 backoffice。
"""

from django.contrib.admin.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.catalog import services as catalog_services
from apps.orders import services as order_services
from apps.orders.models import Dispute
from apps.orders.transitions import InvalidTransition

from .services import record_admin_action


def _require_admin(actor):
    if actor is None or not actor.is_active or not actor.is_admin_role:
        raise PermissionDenied("只有管理員可以執行這個操作。")


@transaction.atomic
def rule_dispute(dispute, actor, ruling, now):
    """OP-24：裁決爭議。賣家有理 → 訂單完成；買家有理 → 訂單取消。"""
    _require_admin(actor)
    try:
        order_services.rule_dispute(dispute, actor, ruling, now)
    except InvalidTransition as error:
        # 訂單已經不是「爭議處理中」；和其他前置條件不符一樣，以 ValidationError 回報
        raise ValidationError(str(error))
    record_admin_action(actor, dispute, f"裁決爭議：{Dispute.Ruling(ruling).label}（訂單 #{dispute.order_id}）")
    return dispute


@transaction.atomic
def withdraw_listing(listing, actor):
    """OP-25：下架刊登。只有「上架中」的刊登可以下架。"""
    _require_admin(actor)
    try:
        catalog_services.withdraw_listing(listing)
    except catalog_services.InvalidListingTransition:
        raise ValidationError("只有「上架中」的刊登可以下架。")
    record_admin_action(actor, listing, "下架刊登")
    return listing


@transaction.atomic
def suspend_user(user, actor):
    """OP-26：停權使用者。停權後不能登入。"""
    _require_admin(actor)
    if user.is_admin_role:
        raise ValidationError("只能停權一般使用者。")
    if not user.is_active:
        raise ValidationError("這位使用者已經停權。")
    user.is_active = False
    user.save(update_fields=["is_active"])
    record_admin_action(actor, user, "停權使用者")
    return user


@transaction.atomic
def delete_account(user, actor):
    """OP-27：執行刪除帳號申請。刪除帳號的唯一入口（Q-02）。

    - 沒有申請、或有進行中的訂單時拒絕（AI-09）
    - 「上架中」的刊登先下架
    - 訂單、刊登、評價等紀錄保留，使用者欄位由各 model 的 SET_NULL 設為空
    """
    _require_admin(actor)
    if user.deletion_requested_at is None:
        raise ValidationError("這位使用者沒有申請刪除帳號。")
    if order_services.has_orders_in_progress(user):
        raise ValidationError("這位使用者有進行中的訂單，不能刪除帳號。")
    withdrawn = catalog_services.withdraw_active_listings_of(user)
    record_admin_action(actor, user, f"執行刪除帳號申請；下架 {withdrawn} 筆上架中的刊登")
    # Django 內建的後台紀錄會把「暱稱（Email）」存成文字，帳號刪除後不應該留著（NFR-008）。
    # 後台操作紀錄只存「使用者 #編號」，不受影響。
    LogEntry.objects.filter(
        content_type=ContentType.objects.get_for_model(user), object_id=str(user.pk)
    ).delete()
    user.delete()
