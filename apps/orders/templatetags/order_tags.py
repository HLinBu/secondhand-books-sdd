"""orders 提供給範本使用的 tag。其他 app 的頁面透過範本取得評價，不需要 import orders。"""

from django import template
from django.utils.html import format_html

from apps.orders.models import Order
from apps.orders.services import average_rating_for

register = template.Library()

_Status = Order.Status


@register.simple_tag
def average_rating(user):
    """使用者的平均評價（FR-004）；沒有評價時為 None。用法：{% average_rating user as rating %}"""
    if user is None:  # 帳號已刪除：沒有對象可以計算
        return None
    return average_rating_for(user)


# 訂單狀態：（.status-badge 的修飾 class, Bootstrap Icons 的圖示）
_STATUS_BADGES = {
    _Status.AWAITING_SHIPMENT: ("warning", "bi-hourglass-split"),
    _Status.SHIPPING: ("info", "bi-truck"),
    _Status.AWAITING_CONFIRMATION: ("warning", "bi-box-seam"),
    _Status.COMPLETED: ("", "bi-check2-all"),
    _Status.CANCELLED: ("muted", "bi-x-circle"),
    _Status.DISPUTED: ("danger", "bi-exclamation-triangle-fill"),
}


@register.simple_tag
def order_status_badge(order):
    """訂單狀態標籤。用法：{% order_status_badge order %}"""
    modifier, icon = _STATUS_BADGES[order.status]
    return format_html(
        '<span class="status-badge {}"><i class="bi {}" aria-hidden="true"></i> {}</span>',
        modifier,
        icon,
        order.get_status_display(),
    )


@register.filter
def star_text(stars):
    """把星等變成 5 個星號，例如 4 → ★★★★☆。"""
    return "★" * stars + "☆" * (5 - stars)


@register.filter
def star_icons(rating):
    """把星等（可為小數）變成 5 個 Bootstrap Icons 名稱：star-fill、star-half 或 star。"""
    if rating is None:
        return []
    icons = []
    for position in range(1, 6):
        if rating >= position - 0.25:
            icons.append("star-fill")
        elif rating >= position - 0.75:
            icons.append("star-half")
        else:
            icons.append("star")
    return icons


# 主要流程的四個步驟
_MAIN_STEPS = [_Status.AWAITING_SHIPMENT, _Status.SHIPPING, _Status.AWAITING_CONFIRMATION, _Status.COMPLETED]


def _step(label, state, icon="", time=None):
    return {"label": label, "state": state, "icon": icon, "time": time}


@register.simple_tag
def order_steps(order, shipment=None, dispute=None):
    """訂單詳情的進度條：每一步的名稱與狀態（done、current、complete、alert、cancelled、upcoming）。

    只用來顯示；訂單能做什麼仍由 services.allowed_actions 決定。
    用法：{% order_steps order shipment dispute as steps %}
    """
    times = [
        order.created_at,
        shipment.shipped_at if shipment else None,
        shipment.picked_up_at if shipment else None,
        order.completed_at,
    ]
    labels = [_Status(status).label for status in _MAIN_STEPS]
    dispute_time = dispute.created_at if dispute else None

    if order.status == _Status.CANCELLED:
        # 取消前走到哪一步：有取貨時間 → 待確認收貨；有出貨 → 運送中；否則待出貨
        reached = 2 if times[2] else 1 if times[1] else 0
        steps = [_step(labels[i], "done", "check-lg", times[i]) for i in range(reached + 1)]
        if dispute:
            steps.append(_step("爭議處理", "done", "check-lg", dispute_time))
        steps.append(_step(_Status.CANCELLED.label, "cancelled", "x-lg", order.cancelled_at))
        return steps

    if order.status == _Status.DISPUTED:
        steps = [_step(labels[i], "done", "check-lg", times[i]) for i in range(3)]
        steps.append(_step(_Status.DISPUTED.label, "alert", "exclamation-lg", dispute_time))
        steps.append(_step("等待裁決", "upcoming"))
        return steps

    current = _MAIN_STEPS.index(order.status)
    steps = []
    for index, label in enumerate(labels):
        if index < current:
            steps.append(_step(label, "done", "check-lg", times[index]))
        elif index == current:
            done = order.status == _Status.COMPLETED
            steps.append(_step(label, "complete" if done else "current", "check-lg" if done else "", times[index]))
        else:
            steps.append(_step(label, "upcoming"))
        if index == 2 and dispute and order.status == _Status.COMPLETED:
            steps.append(_step("爭議處理", "done", "check-lg", dispute_time))
    return steps
