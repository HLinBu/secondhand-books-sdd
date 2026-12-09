from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from apps.accounts.tests.factories import make_admin, make_user
from apps.orders.models import Order

from .factories import RECIPIENT, make_order

Status = Order.Status


class RecipientInfoTests(TestCase):
    """FR-022、NFR-007：收件資訊的顯示規則只寫在 Order.recipient_info_for（HW5 design review #6）。"""

    def test_seller_cannot_see_recipient_after_completion(self):
        cases = [
            (Status.AWAITING_SHIPMENT, True),
            (Status.SHIPPING, True),
            (Status.AWAITING_CONFIRMATION, True),
            (Status.DISPUTED, True),
            (Status.COMPLETED, False),
            (Status.CANCELLED, False),
        ]
        for status, visible in cases:
            with self.subTest(status=status):
                order = make_order(status=status)
                info = order.recipient_info_for(order.seller)
                self.assertEqual(info is not None, visible)
                self.assertIsNone(order.recipient_info_for(make_user()))

    def test_seller_sees_the_three_recipient_fields(self):
        order = make_order(status=Status.AWAITING_SHIPMENT)
        self.assertEqual(order.recipient_info_for(order.seller), RECIPIENT)

    def test_buyer_always_sees_own_recipient_info(self):
        for status in Status.values:
            with self.subTest(status=status):
                order = make_order(status=status)
                self.assertEqual(order.recipient_info_for(order.buyer), RECIPIENT)

    def test_everyone_else_gets_nothing(self):
        order = make_order(status=Status.AWAITING_SHIPMENT)
        for viewer in [make_user(), make_admin(), AnonymousUser(), None]:
            with self.subTest(viewer=viewer):
                self.assertIsNone(order.recipient_info_for(viewer))

    def test_deleted_seller_does_not_match_anonymous_viewer(self):
        order = make_order(status=Status.AWAITING_SHIPMENT)
        order.seller.delete()
        order.refresh_from_db()
        self.assertIsNone(order.seller)
        self.assertIsNone(order.recipient_info_for(AnonymousUser()))
        self.assertIsNone(order.recipient_info_for(None))
