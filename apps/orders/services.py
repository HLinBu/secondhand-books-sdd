"""orders 對外的入口：下單、履約、取消、爭議、評價（OP-13 至 OP-21）。

每個函式自己負責交易邊界：先檢查輸入，再把狀態轉換和相關資料放在同一個
transaction.atomic() 裡（HW5 design review #7）。
"""

import datetime
import logging
from typing import NamedTuple

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Avg
from django.utils import timezone

from apps.catalog.models import Listing
from apps.catalog.services import reserve_listing
from apps.catalog.uploads import delete_files_on_error
from apps.catalog.images import sanitize_image
from apps.catalog.validators import validate_photos

from .models import Dispute, DisputeEvidence, Order, Review, Shipment
from .transitions import TRANSITIONS, Event, InvalidTransition, apply_event

logger = logging.getLogger(__name__)

REVIEW_WINDOW = datetime.timedelta(days=14)  # FR-026
SHIP_DEADLINE = datetime.timedelta(days=3)  # FR-019：從下單時間起算
CONFIRM_DEADLINE = datetime.timedelta(days=3)  # FR-020：從取貨時間起算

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


def place_order(buyer, listing_id, recipient, now=None, expected_price=None):
    """OP-13：下單。recipient 是 RecipientInfo。同一筆刊登同時下單只有一筆成立（NFR-002）。

    expected_price 是買家在下單頁看到的價格；賣家在買家送出前改了價格時拒絕，
    買家不會用沒看過的價格成交。
    """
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
        if expected_price is not None and listing.price != expected_price:
            raise ValidationError(f"這筆刊登的價格已改為 {listing.price} 元，請確認後再下單。")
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
    if now >= ship_deadline(order):
        # 期限處理指令還沒執行時，逾期的訂單也不能再出貨（FR-019）
        raise ValidationError("已超過出貨期限（下單後 3 天），這筆訂單會自動取消。")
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
        shipment = Shipment.objects.filter(order=order).first()
        if shipment is None:
            raise ValidationError("這筆訂單沒有物流紀錄，無法標記取貨。")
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
    deadline = confirm_deadline(order)
    if deadline is not None and now >= deadline:
        # 取貨後 3 天內沒有確認也沒有提出爭議，就會自動確認收貨（FR-020）
        raise ValidationError("已超過提出爭議的期限（取貨後 3 天），這筆訂單會自動完成。")
    # 交易 rollback 不會刪檔案，失敗時把已存檔的證據照片刪掉
    with delete_files_on_error() as saved_files, transaction.atomic():
        apply_event(order, Event.OPEN_DISPUTE, now)
        dispute = Dispute.objects.create(order=order, reason=reason, created_at=now)
        for photo in photos:
            # 存檔前去掉 EXIF（GPS 位置等）並縮小過大的圖片
            saved_files.append(DisputeEvidence.objects.create(dispute=dispute, image=sanitize_image(photo)).image)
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
    if reviewee is None:
        raise ValidationError("對方的帳號已刪除，無法評價。")
    already_reviewed = ValidationError("你已經評價過這筆訂單。")
    if Review.objects.filter(order=order, reviewer=reviewer).exists():
        raise already_reviewed
    review = Review(order=order, reviewer=reviewer, reviewee=reviewee, stars=stars, content=content, created_at=now)
    review.full_clean()
    try:
        with transaction.atomic():
            review.save()
    except IntegrityError:
        # 同一個人連按兩次：兩個請求都通過上面的檢查，由資料庫的唯一限制擋下第二筆
        raise already_reviewed
    return review


def average_rating_for(user):
    """FR-004：使用者收到的所有評價星等平均（當買家與當賣家合計）；沒有評價時回傳 None。

    放在 orders 是因為 Review 屬於 orders；accounts 不需要認識 Review（HW5 design review #4）。
    """
    return Review.objects.filter(reviewee=user).aggregate(average=Avg("stars"))["average"]


def with_average_rating(users):
    """替使用者的 queryset 一次算好 average_rating，列表頁用這個避免每列查一次。"""
    return users.annotate(average_rating=Avg("reviews_received__stars"))


# --- 期限處理 ---------------------------------------------------------------


class DeadlineResult(NamedTuple):
    cancelled: int
    completed: int
    failed: int


def process_deadlines(now):
    """OP-17：處理逾期訂單，回傳 DeadlineResult（自動取消、自動完成、處理失敗的筆數）。

    只看「待出貨」與「待確認收貨」；「爭議處理中」不在查詢條件裡，所以不會被處理（AI-05）。
    """
    unshipped = Order.objects.filter(status=Order.Status.AWAITING_SHIPMENT, created_at__lte=now - SHIP_DEADLINE)
    unconfirmed = Order.objects.filter(
        status=Order.Status.AWAITING_CONFIRMATION, shipment__picked_up_at__lte=now - CONFIRM_DEADLINE
    )
    cancelled, failed_cancel = _apply_to_each(unshipped, Event.AUTO_CANCEL, now)
    completed, failed_confirm = _apply_to_each(unconfirmed, Event.AUTO_CONFIRM, now)
    return DeadlineResult(cancelled, completed, failed_cancel + failed_confirm)


def _apply_to_each(orders, event, now):
    """逐筆套用事件，回傳（成功筆數, 失敗筆數）。一筆失敗不影響其他筆。"""
    done = failed = 0
    for order in orders.select_related("listing"):
        try:
            apply_event(order, event, now)
        except InvalidTransition:
            continue  # 查詢之後訂單剛好被使用者改掉（例如同時出貨），這筆就不處理
        except Exception:
            # 例如刊登狀態和訂單對不上。記下來繼續處理下一筆，否則這一筆會讓之後每次執行都中斷
            logger.exception("訂單 #%s 的期限處理失敗（%s）", order.pk, event.value)
            failed += 1
            continue
        done += 1
    return done, failed


# --- 給頁面的查詢 -----------------------------------------------------------

# 操作名稱：（買家的事件, 賣家的事件）；None 表示這個角色不能做
_ACTION_EVENTS = {
    "ship": (None, Event.SHIP),
    "pickup": (Event.PICK_UP, None),
    "confirm": (Event.CONFIRM, None),
    "cancel": (Event.CANCEL_BY_BUYER, Event.CANCEL_BY_SELLER),
    "dispute": (Event.OPEN_DISPUTE, None),
}


def allowed_actions(order, user, now):
    """user 現在可以對這筆訂單做的操作名稱，訂單詳情用來決定顯示哪些按鈕。

    狀態是否允許直接查轉換表，不另外寫一份規則；真正的檢查仍在上面各個函式。
    """
    is_buyer, is_seller = _is(user, order.buyer_id), _is(user, order.seller_id)
    actions = set()
    for action, (buyer_event, seller_event) in _ACTION_EVENTS.items():
        event = buyer_event if is_buyer else seller_event if is_seller else None
        if event is not None and (order.status, event) in TRANSITIONS:
            actions.add(action)
    if now >= ship_deadline(order):
        actions.discard("ship")
    dispute_deadline = confirm_deadline(order)
    if dispute_deadline is not None and now >= dispute_deadline:
        actions.discard("dispute")
    if _can_review(order, user, now):
        actions.add("review")
    return actions


def _can_review(order, user, now):
    """user 現在可不可以評價這筆訂單：是買賣雙方之一、對方帳號還在、在期限內、還沒評價過。"""
    is_buyer = _is(user, order.buyer_id)
    if not is_buyer and not _is(user, order.seller_id):
        return False
    counterpart_id = order.seller_id if is_buyer else order.buyer_id
    deadline = review_deadline(order)
    if counterpart_id is None or deadline is None or now >= deadline:
        return False
    return not Review.objects.filter(order=order, reviewer=user).exists()


def ship_deadline(order):
    """出貨截止時間"""
    return order.created_at + SHIP_DEADLINE


def confirm_deadline(order):
    """買家可以確認收貨或提出爭議到什麼時候（FR-020）；還沒取貨時為 None。"""
    picked_up_at = Shipment.objects.filter(order=order).values_list("picked_up_at", flat=True).first()
    return picked_up_at + CONFIRM_DEADLINE if picked_up_at is not None else None


def review_deadline(order):
    """可以評價到什麼時候（FR-026）；訂單還沒完成時為 None。"""
    if order.status != Order.Status.COMPLETED or order.completed_at is None:
        return None
    return order.completed_at + REVIEW_WINDOW


# --- 給其他模組的查詢 -------------------------------------------------------


def has_orders_in_progress(user):
    """使用者是否有進行中的訂單（買家或賣家）。有的話不能刪除帳號（AI-09）。"""
    return Order.objects.involving(user).in_progress().exists()
