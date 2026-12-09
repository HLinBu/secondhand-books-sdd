from django.test import TestCase

from apps.catalog.models import Listing
from apps.catalog.services import InvalidListingTransition
from apps.orders.models import Order
from apps.orders.transitions import TRANSITIONS, Event, InvalidTransition, apply_event

from .factories import NOW, make_order

Status = Order.Status
Reason = Order.CancelReason
Sold, Active, Reserved = Listing.Status.SOLD, Listing.Status.ACTIVE, Listing.Status.RESERVED

# data-model「訂單狀態轉換」的每一列（下單由 place_order 建立訂單，不在這張表）：
# 從, 事件, 到, 刊登狀態, 取消原因
EXPECTED = [
    (Status.AWAITING_SHIPMENT, Event.SHIP, Status.SHIPPING, Reserved, ""),
    (Status.AWAITING_SHIPMENT, Event.AUTO_CANCEL, Status.CANCELLED, Active, Reason.NOT_SHIPPED_IN_TIME),
    (Status.AWAITING_SHIPMENT, Event.CANCEL_BY_BUYER, Status.CANCELLED, Active, Reason.BUYER_BEFORE_SHIPMENT),
    (Status.AWAITING_SHIPMENT, Event.CANCEL_BY_SELLER, Status.CANCELLED, Active, Reason.SELLER_BEFORE_SHIPMENT),
    (Status.SHIPPING, Event.PICK_UP, Status.AWAITING_CONFIRMATION, Reserved, ""),
    (Status.AWAITING_CONFIRMATION, Event.CONFIRM, Status.COMPLETED, Sold, ""),
    (Status.AWAITING_CONFIRMATION, Event.AUTO_CONFIRM, Status.COMPLETED, Sold, ""),
    (Status.AWAITING_CONFIRMATION, Event.OPEN_DISPUTE, Status.DISPUTED, Reserved, ""),
    (Status.DISPUTED, Event.RULE_FOR_SELLER, Status.COMPLETED, Sold, ""),
    (Status.DISPUTED, Event.RULE_FOR_BUYER, Status.CANCELLED, Active, Reason.DISPUTE_FOR_BUYER),
]


class TransitionTableTests(TestCase):
    """NFR-001、research R-04：訂單狀態只能依轉換表變更（HW5 design review #7）。"""

    def test_every_transition_in_data_model(self):
        for source, event, target, listing_status, cancel_reason in EXPECTED:
            with self.subTest(source=source, event=event):
                order = make_order(status=source)
                apply_event(order, event, now=NOW)
                order.refresh_from_db()
                self.assertEqual(order.status, target)
                self.assertEqual(order.listing.status, listing_status)
                self.assertEqual(order.cancel_reason, cancel_reason)
                self.assertEqual(order.completed_at, NOW if target == Status.COMPLETED else None)
                self.assertEqual(order.cancelled_at, NOW if target == Status.CANCELLED else None)

    def test_table_has_no_transition_outside_data_model(self):
        self.assertEqual(set(TRANSITIONS), {(source, event) for source, event, *_ in EXPECTED})

    def test_every_other_combination_is_rejected_and_changes_nothing(self):
        for source in Status.values:
            for event in Event:
                if (source, event) in TRANSITIONS:
                    continue
                with self.subTest(source=source, event=event):
                    order = make_order(status=source)
                    listing_status = order.listing.status
                    with self.assertRaises(InvalidTransition):
                        apply_event(order, event, now=NOW)
                    self.assertEqual(order.status, source)
                    order.refresh_from_db()
                    self.assertEqual(order.status, source)
                    self.assertEqual(order.listing.status, listing_status)

    def test_cancel_reason_is_determined_by_event(self):
        order = make_order(status=Status.AWAITING_SHIPMENT)
        apply_event(order, Event.CANCEL_BY_SELLER, now=NOW)
        self.assertEqual(order.cancel_reason, Reason.SELLER_BEFORE_SHIPMENT)

    def test_stale_order_cannot_apply_a_second_event(self):
        order = make_order(status=Status.AWAITING_SHIPMENT)
        stale = Order.objects.get(pk=order.pk)
        apply_event(order, Event.SHIP, now=NOW)
        with self.assertRaises(InvalidTransition):
            apply_event(stale, Event.CANCEL_BY_BUYER, now=NOW)  # 出貨後不能取消（FR-027）
        order.refresh_from_db()
        self.assertEqual(order.status, Status.SHIPPING)
        self.assertEqual(order.listing.status, Reserved)

    def test_order_is_not_changed_when_listing_cannot_follow(self):
        order = make_order(status=Status.AWAITING_CONFIRMATION)
        Listing.objects.filter(pk=order.listing_id).update(status=Listing.Status.WITHDRAWN)
        with self.assertRaises(InvalidListingTransition):
            apply_event(order, Event.CONFIRM, now=NOW)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.AWAITING_CONFIRMATION)
        self.assertIsNone(order.completed_at)
