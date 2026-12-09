"""favorites 對外的入口：收藏書目（OP-29）、到貨通知（OP-30）、查看站內通知（OP-31）。

誰可以改哪一筆收藏由呼叫端檢查（頁面只取自己的收藏）。
"""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from .models import Favorite, Notification

ALREADY_FAVORITED = "你已經收藏過這本書。"


def add_favorite(user, book, notify=True):
    """收藏書目，並設定是否通知（OP-29、FR-032）。同一使用者對同一書目只能收藏一次。

    不先查詢再建立：直接建立並靠資料庫的唯一限制擋重複，兩個請求同時送出時也只會有一筆。
    """
    try:
        with transaction.atomic():
            return Favorite.objects.create(user=user, book=book, notify=notify)
    except IntegrityError:
        if Favorite.objects.filter(user=user, book=book).exists():
            raise ValidationError(ALREADY_FAVORITED) from None
        raise


def set_notify(favorite, notify):
    """開啟或關閉這筆收藏的到貨通知（pages.md：修改是否通知）。"""
    favorite.notify = bool(notify)
    favorite.save(update_fields=["notify"])


def remove_favorite(favorite):
    """取消收藏。已經建立的通知保留。"""
    favorite.delete()


def notification_content(listing):
    """通知內容的文字快照：之後書名或價格改了，舊通知不跟著變。"""
    return f"你收藏的《{listing.book.title}》有新的刊登，售價 {listing.price:,} 元"


def notify_favoriters(listing):
    """為收藏這本書且開啟通知的使用者各建立一則站內通知（OP-30、FR-033、AI-07）。

    刊登的賣家自己收藏了這本書時，不通知賣家自己的刊登。回傳建立的通知數。
    """
    recipients = (
        Favorite.objects.filter(book_id=listing.book_id, notify=True)
        .exclude(user_id=listing.seller_id)
        .values_list("user_id", flat=True)
    )
    content = notification_content(listing)
    notifications = [Notification(recipient_id=user_id, listing=listing, content=content) for user_id in recipients]
    Notification.objects.bulk_create(notifications)
    return len(notifications)


def unread_count(user):
    """使用者的未讀通知數（導覽列）。"""
    return Notification.objects.filter(recipient=user, is_read=False).count()


def mark_all_read(user, notification_ids=None):
    """把使用者的未讀通知標為已讀（OP-31）。

    傳入 notification_ids 時只標這些：通知頁只標「這次有顯示出來的」，
    顯示之後才建立的通知仍是未讀。
    """
    unread = Notification.objects.filter(recipient=user, is_read=False)
    if notification_ids is not None:
        unread = unread.filter(pk__in=notification_ids)
    return unread.update(is_read=True)
