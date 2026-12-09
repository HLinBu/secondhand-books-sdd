"""orders 提供給範本使用的 tag。其他 app 的頁面透過範本取得評價，不需要 import orders。"""

from django import template
from django.utils.html import format_html

from apps.orders.models import Order
from apps.orders.services import average_rating_for

register = template.Library()


@register.simple_tag
def average_rating(user):
    """使用者的平均評價（FR-004）；沒有評價時為 None。用法：{% average_rating user as rating %}"""
    return average_rating_for(user)


# 訂單狀態：（.status-badge 的修飾 class, Bootstrap Icons 的圖示）
_STATUS_BADGES = {
    Order.Status.AWAITING_SHIPMENT: ("warning", "bi-hourglass-split"),
    Order.Status.SHIPPING: ("", "bi-truck"),
    Order.Status.AWAITING_CONFIRMATION: ("warning", "bi-box-seam"),
    Order.Status.COMPLETED: ("", "bi-check2-all"),
    Order.Status.CANCELLED: ("muted", "bi-x-circle"),
    Order.Status.DISPUTED: ("danger", "bi-exclamation-triangle"),
}


@register.simple_tag
def order_status_badge(order):
    """訂單狀態標籤。用法：{% order_status_badge order %}"""
    modifier, icon = _STATUS_BADGES[order.status]
    return format_html(
        '<span class="status-badge {}"><i class="bi {}"></i> {}</span>', modifier, icon, order.get_status_display()
    )


@register.filter
def star_text(stars):
    """把星等變成 5 個星號，例如 4 → ★★★★☆。"""
    return "★" * stars + "☆" * (5 - stars)
