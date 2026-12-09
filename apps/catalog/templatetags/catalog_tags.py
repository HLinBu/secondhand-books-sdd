"""catalog 頁面用的範本工具：刊登狀態標籤。範本不需要認識狀態代碼。"""

from django import template
from django.utils.html import format_html

from apps.catalog.models import Listing

register = template.Library()

_Status = Listing.Status

# 狀態：（.status-badge 的變化樣式, Bootstrap Icons 圖示）
_BADGES = {
    _Status.ACTIVE: ("", "bi-check-circle"),
    _Status.RESERVED: ("warning", "bi-hourglass-split"),
    _Status.SOLD: ("muted", "bi-bag-check"),
    _Status.WITHDRAWN: ("muted", "bi-eye-slash"),
}


@register.simple_tag
def listing_status_badge(listing):
    """刊登狀態標籤（AI-03）。用法：{% listing_status_badge listing %}"""
    variant, icon = _BADGES[listing.status]
    return format_html(
        '<span class="status-badge {}"><i class="bi {}"></i> {}</span>',
        variant,
        icon,
        listing.get_status_display(),
    )


@register.filter
def is_active(listing):
    """刊登是否為「上架中」：只有這個狀態可以下單、修改、下架（FR-010、FR-014）。"""
    return listing.status == _Status.ACTIVE
