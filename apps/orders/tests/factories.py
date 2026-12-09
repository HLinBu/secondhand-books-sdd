import datetime

from apps.accounts.tests.factories import make_user
from apps.catalog.models import Listing
from apps.catalog.tests.factories import make_listing
from apps.orders.models import Dispute, Order, RecipientInfo, Review

NOW = datetime.datetime(2026, 12, 1, 12, 0, tzinfo=datetime.timezone.utc)

# 虛構的收件資訊，不是真實個人資料
RECIPIENT = RecipientInfo(name="測試收件人", phone="0900000000", address_or_store="測試門市")

_LISTING_STATUS_FOR_ORDER = {
    Order.Status.COMPLETED: Listing.Status.SOLD,
    Order.Status.CANCELLED: Listing.Status.ACTIVE,
}


def make_order(status=Order.Status.AWAITING_SHIPMENT, **fields):
    """直接建立指定狀態的訂單，刊登狀態依 data-model 的連動規則設定。"""
    seller = fields.pop("seller", None)
    listing = fields.pop("listing", None)
    if listing is None:
        listing = make_listing(
            seller=seller or make_user(),
            status=_LISTING_STATUS_FOR_ORDER.get(status, Listing.Status.RESERVED),
        )
    if "buyer" not in fields:
        fields["buyer"] = make_user()
    fields.setdefault("created_at", NOW)
    if status == Order.Status.COMPLETED:
        fields.setdefault("completed_at", NOW)
    if status == Order.Status.CANCELLED:
        fields.setdefault("cancelled_at", NOW)
        fields.setdefault("cancel_reason", Order.CancelReason.BUYER_BEFORE_SHIPMENT)
    return Order.objects.create(
        seller=listing.seller,
        listing=listing,
        price=listing.price,
        status=status,
        recipient_name=RECIPIENT.name,
        recipient_phone=RECIPIENT.phone,
        recipient_address_or_store=RECIPIENT.address_or_store,
        **fields,
    )


def make_review(reviewee, stars, as_seller=True):
    """建立一筆 reviewee 收到的評價；as_seller 決定他在那筆訂單是賣家還是買家。"""
    if as_seller:
        order = make_order(status=Order.Status.COMPLETED, seller=reviewee)
        reviewer = order.buyer
    else:
        order = make_order(status=Order.Status.COMPLETED, buyer=reviewee)
        reviewer = order.seller
    return Review.objects.create(
        order=order, reviewer=reviewer, reviewee=reviewee, stars=stars, content="測試評價", created_at=NOW
    )


def make_dispute(**fields):
    order = fields.pop("order", None) or make_order(status=Order.Status.DISPUTED)
    fields.setdefault("reason", "書況與描述不符")
    fields.setdefault("created_at", NOW)
    return Dispute.objects.create(order=order, **fields)
