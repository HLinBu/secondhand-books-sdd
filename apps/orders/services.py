"""orders 對外的入口：下單、履約、取消、爭議、評價（OP-13 至 OP-21）。

每個函式自己負責交易邊界：先檢查輸入，再把狀態轉換和相關資料放在同一個
transaction.atomic() 裡（HW5 design review #7）。
"""

import datetime

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Avg
from django.utils import timezone

from apps.catalog.models import Listing
from apps.catalog.services import reserve_listing
from apps.catalog.validators import validate_photos

from .models import Dispute, DisputeEvidence, Order, Review, Shipment
from .transitions import Event, apply_event

REVIEW_WINDOW = datetime.timedelta(days=14)  # FR-026

_LISTING_UNAVAILABLE = "這筆刊登目前無法下單。"


def _is(user, user_id):
    return user is not None and user.pk is not None and user.pk == user_id


def _require_buyer(order, user):
    if not _is(user, order.buyer_id):
        raise PermissionDenied("只有這筆訂單的買家可以執行這個操作。")


def _require_seller(order, user):
    if not _is(user, order.seller_id):
        raise PermissionDenied("只有這筆訂單的賣家可以執行這個操作。")


# --- 下單與履約 -------------------------------------------------------------


def place_order(buyer, listing_id, recipient, now=None):
    """OP-13：下單。recipient 是 RecipientInfo。同一筆刊登同時下單只有一筆成立（NFR-002）。"""
    if not buyer.can_trade:
        raise PermissionDenied("請先完成 Email 驗證，才能下單。")
    listing = Listing.objects.filter(pk=listing_id).first()
    if listing is None or listing.seller_id is None:
        raise ValidationError(_LISTING_UNAVAILABLE)
    if listing.seller_id == buyer.pk:
        raise ValidationError("不能對自己的刊登下單。")

    with transaction.atomic():
        if not reserve_listing(listing.pk):
            raise ValidationError(_LISTING_UNAVAILABLE)
        # 鎖定之後賣家不能再修改刊登，這時讀到的價格就是成交價
        listing.refresh_from_db()
        order = Order(
            buyer=buyer,
            seller=listing.seller,
            listing=listing,
            price=listing.price,
            created_at=now or timezone.now(),
            recipient_name=recipient.name,
            recipient_phone=recipient.phone,
            recipient_address_or_store=recipient.address_or_store,
        )
        order.full_clean()  # 收件資訊缺漏時丟出 ValidationError，刊登的鎖定一併 rollback
        order.save()
    return order


def ship(order, seller, method, tracking_number, now):
    """OP-14：賣家標記出貨，建立物流紀錄。"""
    _require_seller(order, seller)
    shipment = Shipment(order=order, method=method, tracking_number=tracking_number.strip(), shipped_at=now)
    shipment.full_clean(validate_unique=False)
    with transaction.atomic():
        apply_event(order, Event.SHIP, now)
        shipment.save()
    return shipment


def pickup(order, buyer, now):
    """OP-15：買家標記已取貨。"""
    _require_buyer(order, buyer)
    with transaction.atomic():
        apply_event(order, Event.PICK_UP, now)
        shipment = order.shipment
        shipment.status = Shipment.Status.PICKED_UP
        shipment.picked_up_at = now
        shipment.save(update_fields=["status", "picked_up_at"])
    return order


def confirm(order, buyer, now):
    """OP-16：買家確認收貨。"""
    _require_buyer(order, buyer)
    return apply_event(order, Event.CONFIRM, now)


# --- 售後 -------------------------------------------------------------------


def cancel_order(order, user, now):
    """OP-19：出貨前取消。取消原因由「誰取消」決定，寫在轉換表裡。"""
    if _is(user, order.buyer_id):
        event = Event.CANCEL_BY_BUYER
    elif _is(user, order.seller_id):
        event = Event.CANCEL_BY_SELLER
    else:
        raise PermissionDenied("只有這筆訂單的買家或賣家可以取消。")
    return apply_event(order, event, now)


def open_dispute(order, buyer, reason, photos, now):
    """OP-20：買家提出爭議，附 1 到 5 張證據照片。"""
    _require_buyer(order, buyer)
    reason = reason.strip()
    if not reason:
        raise ValidationError("請填寫爭議原因。")
    photos = list(photos)
    validate_photos(photos)
    with transaction.atomic():
        apply_event(order, Event.OPEN_DISPUTE, now)
        dispute = Dispute.objects.create(order=order, reason=reason, created_at=now)
        for photo in photos:
            DisputeEvidence.objects.create(dispute=dispute, image=photo)
    return dispute


def rule_dispute(dispute, ruled_by, ruling, now):
    """裁決爭議並記錄裁決者與時間。

    這裡不檢查 ruled_by 的角色，也不寫後台操作紀錄；管理員的入口是
    backoffice.operations.rule_dispute（OP-24）。
    """
    events = {Dispute.Ruling.SELLER: Event.RULE_FOR_SELLER, Dispute.Ruling.BUYER: Event.RULE_FOR_BUYER}
    if ruling not in events:
        raise ValidationError("裁決結果必須是賣家有理或買家有理。")
    if dispute.ruling:
        raise ValidationError("這筆爭議已經裁決。")
    with transaction.atomic():
        apply_event(dispute.order, events[ruling], now)
        dispute.ruling = ruling
        dispute.ruled_by = ruled_by
        dispute.ruled_at = now
        dispute.save(update_fields=["ruling", "ruled_by", "ruled_at"])
    return dispute


# --- 評價 -------------------------------------------------------------------


def create_review(order, reviewer, stars, content, now):
    """OP-21：訂單完成後 14 天內，買家與賣家各可評價對方一次。"""
    if order.status != Order.Status.COMPLETED:
        raise ValidationError("只有已完成的訂單可以評價。")
    if now - order.completed_at >= REVIEW_WINDOW:
        raise ValidationError("已超過評價期限（訂單完成後 14 天）。")
    if _is(reviewer, order.buyer_id):
        reviewee = order.seller
    elif _is(reviewer, order.seller_id):
        reviewee = order.buyer
    else:
        raise PermissionDenied("只有這筆訂單的買家或賣家可以評價。")
    if Review.objects.filter(order=order, reviewer=reviewer).exists():
        raise ValidationError("你已經評價過這筆訂單。")
    review = Review(order=order, reviewer=reviewer, reviewee=reviewee, stars=stars, content=content, created_at=now)
    review.full_clean()
    review.save()
    return review


def average_rating_for(user):
    """FR-004：使用者收到的所有評價星等平均（當買家與當賣家合計）；沒有評價時回傳 None。

    放在 orders 是因為 Review 屬於 orders；accounts 不需要認識 Review（HW5 design review #4）。
    """
    return Review.objects.filter(reviewee=user).aggregate(average=Avg("stars"))["average"]


def with_average_rating(users):
    """替使用者的 queryset 一次算好 average_rating，列表頁用這個避免每列查一次。"""
    return users.annotate(average_rating=Avg("reviews_received__stars"))


# --- 給其他模組的查詢 -------------------------------------------------------


def has_orders_in_progress(user):
    """使用者是否有進行中的訂單（買家或賣家）。有的話不能刪除帳號（AI-09）。"""
    return Order.objects.involving(user).in_progress().exists()
