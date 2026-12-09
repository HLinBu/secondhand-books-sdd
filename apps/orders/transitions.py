"""訂單狀態轉換的唯一入口（FR-021、NFR-001、research R-04）。

TRANSITIONS 對應 data-model「訂單狀態轉換」的每一列。新增一種轉換只要加一筆資料，
不用修改 apply_event（HW5 design review #7）。
「買家下單」是建立訂單，由 services.place_order 負責，不在這張表。
"""

import enum
from collections.abc import Callable
from dataclasses import dataclass

from django.db import transaction

from apps.catalog.services import mark_listing_sold, release_listing

from .models import Order

_Status = Order.Status
_Reason = Order.CancelReason


class Event(enum.Enum):
    SHIP = "賣家出貨"
    AUTO_CANCEL = "下單後 3 天未出貨"
    CANCEL_BY_BUYER = "出貨前取消（買家）"
    CANCEL_BY_SELLER = "出貨前取消（賣家）"
    PICK_UP = "買家標記已取貨"
    CONFIRM = "買家確認收貨"
    AUTO_CONFIRM = "取貨後逾 3 天"
    OPEN_DISPUTE = "買家提出爭議"
    RULE_FOR_SELLER = "裁決賣家有理"
    RULE_FOR_BUYER = "裁決買家有理"


@dataclass(frozen=True)
class Transition:
    to: str
    listing_effect: Callable | None = None  # 刊登連動：catalog.services 的函式
    cancel_reason: str = ""


def _completed():
    return Transition(to=_Status.COMPLETED, listing_effect=mark_listing_sold)


def _cancelled(reason):
    return Transition(to=_Status.CANCELLED, listing_effect=release_listing, cancel_reason=reason)


TRANSITIONS = {
    (_Status.AWAITING_SHIPMENT, Event.SHIP): Transition(to=_Status.SHIPPING),
    (_Status.AWAITING_SHIPMENT, Event.AUTO_CANCEL): _cancelled(_Reason.NOT_SHIPPED_IN_TIME),
    (_Status.AWAITING_SHIPMENT, Event.CANCEL_BY_BUYER): _cancelled(_Reason.BUYER_BEFORE_SHIPMENT),
    (_Status.AWAITING_SHIPMENT, Event.CANCEL_BY_SELLER): _cancelled(_Reason.SELLER_BEFORE_SHIPMENT),
    (_Status.SHIPPING, Event.PICK_UP): Transition(to=_Status.AWAITING_CONFIRMATION),
    (_Status.AWAITING_CONFIRMATION, Event.CONFIRM): _completed(),
    (_Status.AWAITING_CONFIRMATION, Event.AUTO_CONFIRM): _completed(),
    (_Status.AWAITING_CONFIRMATION, Event.OPEN_DISPUTE): Transition(to=_Status.DISPUTED),
    (_Status.DISPUTED, Event.RULE_FOR_SELLER): _completed(),
    (_Status.DISPUTED, Event.RULE_FOR_BUYER): _cancelled(_Reason.DISPUTE_FOR_BUYER),
}

# 進入終止狀態時要記錄時間的欄位（P-06、P-07）
_TIMESTAMP_FIELD = {_Status.COMPLETED: "completed_at", _Status.CANCELLED: "cancelled_at"}


class InvalidTransition(Exception):
    """訂單目前的狀態不允許這個事件。"""


def apply_event(order, event, now):
    """依轉換表變更訂單狀態，並連動刊登、時間與取消原因。表外的轉換丟出 InvalidTransition。

    訂單與刊登在同一個交易內更新。呼叫端若還要建立物流紀錄或爭議案件，
    要自己用 transaction.atomic() 包住整個操作；這裡的 atomic 在外層交易中會變成 savepoint。
    """
    transition = TRANSITIONS.get((order.status, event))
    if transition is None:
        status_label = Order.Status(order.status).label
        raise InvalidTransition(f"「{status_label}」的訂單不能執行「{event.value}」。")

    changes = {"status": transition.to}
    if transition.to in _TIMESTAMP_FIELD:
        changes[_TIMESTAMP_FIELD[transition.to]] = now
    if transition.cancel_reason:
        changes["cancel_reason"] = transition.cancel_reason

    with transaction.atomic():
        # 條件更新：訂單若已被另一個操作改過（例如同時取消與出貨），這裡會更新 0 筆
        updated = Order.objects.filter(pk=order.pk, status=order.status).update(**changes)
        if not updated:
            raise InvalidTransition("訂單狀態已經變更，請重新整理後再試。")
        if transition.listing_effect is not None:
            transition.listing_effect(order.listing)

    for field, value in changes.items():
        setattr(order, field, value)
    return order
