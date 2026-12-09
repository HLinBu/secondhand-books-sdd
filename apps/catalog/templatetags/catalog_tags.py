"""catalog 頁面用的範本工具：刊登狀態標籤、分類圖示、封面佔位色。範本不需要認識狀態代碼。"""

import zlib

from django import template
from django.utils.html import format_html

from apps.catalog.models import Book, Listing

register = template.Library()

_Status = Listing.Status

# 狀態：（.status-badge 的變化樣式, Bootstrap Icons 圖示）。圖示與文字一起顯示，不只靠顏色區分
_BADGES = {
    _Status.ACTIVE: ("", "bi-check-circle-fill"),
    _Status.RESERVED: ("warning", "bi-hourglass-split"),
    _Status.SOLD: ("info", "bi-bag-check-fill"),
    _Status.WITHDRAWN: ("muted", "bi-eye-slash"),
}

# 分類 → 分類膠囊上的圖示
_CATEGORY_ICONS = {
    Book.Category.TEXTBOOK: "bi-mortarboard",
    Book.Category.FICTION: "bi-feather",
    Book.Category.BUSINESS: "bi-graph-up-arrow",
    Book.Category.LANGUAGE: "bi-translate",
    Book.Category.COMPUTING: "bi-cpu",
    Book.Category.ART: "bi-palette",
    Book.Category.CHILDREN: "bi-balloon",
    Book.Category.OTHER: "bi-bookmarks",
}

COVER_TONES = 8


@register.simple_tag
def listing_status_badge(listing):
    """刊登狀態標籤（AI-03）。用法：{% listing_status_badge listing %}"""
    variant, icon = _BADGES[listing.status]
    return format_html(
        '<span class="status-badge {}"><i class="bi {}" aria-hidden="true"></i> {}</span>',
        variant,
        icon,
        listing.get_status_display(),
    )


@register.filter
def is_active(listing):
    """刊登是否為「上架中」：只有這個狀態可以下單、修改、下架（FR-010、FR-014）。"""
    return listing.status == _Status.ACTIVE


@register.filter
def category_icon(category):
    """分類代碼對應的 Bootstrap Icons class。"""
    return _CATEGORY_ICONS.get(category, "bi-bookmarks")


@register.filter
def cover_tone(text):
    """沒有封面時的佔位顏色：同一本書每次都是同一個顏色（0 到 7）。"""
    return zlib.crc32(str(text).encode("utf-8")) % COVER_TONES
