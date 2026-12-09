"""messaging 對外的入口：針對刊登傳訊息（OP-28、FR-031）與查詢訊息。

訊息只能由 send_message 建立。規則：
- 寄件者必須已登入（未停權）。OP-28 的前置條件只有「已登入」，所以不要求 Email 驗證。
- 不是賣家的人：收件者一定是這筆刊登的賣家。
- 賣家：只能回覆曾在這筆刊登傳訊息給他的人（回覆提問者），要指定收件者。
- 不能傳給自己；對方帳號已刪除（欄位為空）時不能再傳（Q-02）。
- 刊登任何狀態都可以傳訊息（交易中、已售出時買賣雙方仍可能需要聯絡）。
  例外是「已下架」：刊登詳情只有賣家看得到（catalog.views.listing_detail），
  所以只有賣家與已經在這筆刊登有訊息往來的人可以繼續，其他人當作刊登不存在。
"""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.utils import timezone

from apps.catalog.models import Listing

from .models import MAX_CONTENT_LENGTH, Message


def _is_logged_in(user):
    return user is not None and user.is_authenticated and user.is_active


def _is_seller(user, listing):
    return listing.seller_id is not None and listing.seller_id == user.pk


def messages_for_listing(listing):
    """這筆刊登的所有訊息，依時間排序。給管理員的爭議裁決頁面使用（FR-025）。"""
    return Message.objects.filter(listing=listing).select_related("sender", "recipient").order_by("created_at", "pk")


def messages_visible_to(user, listing):
    """user 在這筆刊登看得到的訊息：只有自己是寄件者或收件者的訊息。"""
    if user is None or not user.is_authenticated:
        return Message.objects.none()
    return messages_for_listing(listing).filter(Q(sender=user) | Q(recipient=user))


def can_open_thread(user, listing):
    """user 能不能開啟這筆刊登的訊息頁。已下架的刊登只有賣家與已有訊息往來的人可以。"""
    if user is None or not user.is_authenticated:
        return False
    if listing.status != Listing.Status.WITHDRAWN:
        return True
    return _is_seller(user, listing) or messages_visible_to(user, listing).exists()


def asker_count(listing):
    """傳過訊息給賣家的人數（帳號已刪除的不算），顯示在刊登詳情的賣家連結上。"""
    if listing.seller_id is None:
        return 0
    return (
        Message.objects.filter(listing=listing, recipient_id=listing.seller_id, sender__isnull=False)
        .values("sender")
        .distinct()
        .count()
    )


def _clean_content(content):
    content = (content or "").strip()
    if not content:
        raise ValidationError("請輸入訊息內容。")
    if len(content) > MAX_CONTENT_LENGTH:
        raise ValidationError(f"訊息內容最多 {MAX_CONTENT_LENGTH} 個字。")
    return content


def _recipient_for(sender, listing, recipient):
    """依寄件者的角色決定收件者；不符合規則時丟出 ValidationError。"""
    if _is_seller(sender, listing):
        if recipient is None:
            raise ValidationError("請選擇要回覆的買家；帳號已刪除的使用者無法回覆。")
        if recipient.pk == sender.pk:
            raise ValidationError("不能傳訊息給自己。")
        asked = Message.objects.filter(listing=listing, sender=recipient, recipient=sender).exists()
        if not asked:
            raise ValidationError("只能回覆曾在這筆刊登提問的使用者。")
        return recipient

    if listing.seller_id is None:
        raise ValidationError("賣家帳號已刪除，無法傳訊息。")
    if recipient is not None and recipient.pk != listing.seller_id:
        raise ValidationError("訊息只能傳給這筆刊登的賣家。")
    return listing.seller


def send_message(sender, listing, content, recipient=None, now=None):
    """OP-28：針對刊登傳訊息，記錄刊登、寄件者、收件者、內容與時間。

    recipient 只有賣家回覆時需要指定；其他人傳的訊息一律給賣家。
    """
    if not _is_logged_in(sender):
        raise PermissionDenied("請先登入，才能傳訊息。")
    if not can_open_thread(sender, listing):
        raise ValidationError("這筆刊登已下架，無法傳訊息。")
    content = _clean_content(content)
    recipient = _recipient_for(sender, listing, recipient)
    return Message.objects.create(
        listing=listing,
        sender=sender,
        recipient=recipient,
        content=content,
        created_at=now or timezone.now(),
    )
