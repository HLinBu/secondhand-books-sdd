import datetime

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.orders import services
from apps.orders.models import Order, Shipment
from apps.orders.tests.factories import NOW, make_order
from apps.orders.transitions import InvalidTransition


class OrderDeadlineTests(TestCase):
    # 測試 1：第 7 天出貨會被拒絕
    def test_cannot_ship_on_day_7(self):
        order = make_order()

        with self.assertRaises(ValidationError):
            services.ship(
                order,
                order.seller,
                Shipment.Method.HOME_DELIVERY,
                "TEST123456",
                NOW + datetime.timedelta(days=7),
            )

    # 測試 2：拿到貨後不能取消
    def test_cannot_cancel_after_receiving(self):
        order = make_order(status=Order.Status.AWAITING_CONFIRMATION)

        with self.assertRaises(InvalidTransition):
            services.cancel_order(order, order.buyer, NOW)

    # 測試 3：第 14 天不能評價
    def test_cannot_review_on_day_14(self):
        order = make_order(
            status=Order.Status.COMPLETED,
            completed_at=NOW,
        )

        with self.assertRaises(ValidationError):
            services.create_review(
                order,
                order.buyer,
                5,
                "書況很好，出貨很快",
                NOW + datetime.timedelta(days=14),
            )
