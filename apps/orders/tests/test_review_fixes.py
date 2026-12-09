"""程式審查找到的問題的回歸測試：價格變動、期限、資料不一致與重複送出。"""

import datetime
import io
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.db import IntegrityError
from django.test import TestCase, override_settings
from PIL import Image

from apps.accounts.tests.factories import make_user
from apps.catalog.models import Listing
from apps.catalog.tests.factories import make_listing
from apps.orders.models import Dispute, Order, Review, Shipment
from apps.orders.services import (
    allowed_actions, create_review, open_dispute, pickup, place_order, process_deadlines, ship,
)

from .factories import NOW, RECIPIENT, make_order

DAY = datetime.timedelta(days=1)


def photo(name="evidence.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def shipped_and_picked_up(picked_up_at):
    order = make_order(status=Order.Status.AWAITING_CONFIRMATION)
    Shipment.objects.create(
        order=order, method=Shipment.Method.HOME_DELIVERY, tracking_number="TEST-1",
        status=Shipment.Status.PICKED_UP, shipped_at=picked_up_at, picked_up_at=picked_up_at,
    )
    return order


class PriceChangeTests(TestCase):
    def test_order_is_refused_when_price_changed_after_the_buyer_saw_it(self):
        listing = make_listing(price=100)
        Listing.objects.filter(pk=listing.pk).update(price=10_000)  # 賣家在買家送出前改價
        with self.assertRaises(ValidationError):
            place_order(make_user(), listing.pk, RECIPIENT, now=NOW, expected_price=100)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.ACTIVE)
        self.assertFalse(Order.objects.exists())

    def test_order_page_sends_the_price_the_buyer_saw(self):
        listing = make_listing(price=100)
        buyer = make_user()
        self.client.force_login(buyer)
        page = self.client.get(f"/listings/{listing.pk}/order/")
        self.assertContains(page, 'name="expected_price"')
        Listing.objects.filter(pk=listing.pk).update(price=999)
        data = {"name": "測試收件人", "phone": "0900000000", "address_or_store": "測試門市", "expected_price": 100}
        self.client.post(f"/listings/{listing.pk}/order/", data)
        self.assertFalse(Order.objects.exists())


class DeadlineEnforcementTests(TestCase):
    """FR-019、FR-020：期限處理指令還沒執行時，逾期的操作也不能做。"""

    def test_cannot_ship_after_three_days(self):
        order = make_order(status=Order.Status.AWAITING_SHIPMENT, created_at=NOW)
        with self.assertRaises(ValidationError):
            ship(order, order.seller, Shipment.Method.HOME_DELIVERY, "TEST-1", now=NOW + 3 * DAY)
        self.assertNotIn("ship", allowed_actions(order, order.seller, NOW + 3 * DAY))
        ship(order, order.seller, Shipment.Method.HOME_DELIVERY, "TEST-1", now=NOW + 3 * DAY - datetime.timedelta(seconds=1))

    def test_cannot_open_dispute_three_days_after_pickup(self):
        order = shipped_and_picked_up(NOW)
        with self.assertRaises(ValidationError):
            open_dispute(order, order.buyer, "書況不符", [photo()], now=NOW + 3 * DAY)
        self.assertNotIn("dispute", allowed_actions(order, order.buyer, NOW + 3 * DAY))
        self.assertIn("dispute", allowed_actions(order, order.buyer, NOW + DAY))


class InconsistentDataTests(TestCase):
    def test_pickup_without_shipment_is_a_validation_error(self):
        order = make_order(status=Order.Status.SHIPPING)
        with self.assertRaises(ValidationError):
            pickup(order, order.buyer, now=NOW)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.SHIPPING)

    def test_cannot_review_a_deleted_counterpart(self):
        order = make_order(status=Order.Status.COMPLETED)
        order.seller.delete()
        order.refresh_from_db()
        with self.assertRaises(ValidationError):
            create_review(order, order.buyer, 5, "", now=NOW)
        self.assertNotIn("review", allowed_actions(order, order.buyer, NOW))

    def test_double_submitted_review_is_a_validation_error(self):
        order = make_order(status=Order.Status.COMPLETED)
        create_review(order, order.buyer, 5, "", now=NOW)
        with mock.patch.object(Review.objects, "filter") as filter_:  # 模擬兩個請求都通過了 exists() 檢查
            filter_.return_value.exists.return_value = False
            with self.assertRaises(ValidationError):
                create_review(order, order.buyer, 4, "", now=NOW)
        self.assertEqual(Review.objects.count(), 1)


class DeadlineRunTests(TestCase):
    def test_one_failing_order_does_not_stop_the_others(self):
        good = [make_order(status=Order.Status.AWAITING_SHIPMENT, created_at=NOW) for _ in range(2)]
        bad = make_order(status=Order.Status.AWAITING_SHIPMENT, created_at=NOW + datetime.timedelta(minutes=1))
        Listing.objects.filter(pk=bad.listing_id).update(status=Listing.Status.ACTIVE)  # 和訂單對不上
        with self.assertLogs("apps.orders.services", level="ERROR"):
            result = process_deadlines(NOW + 4 * DAY)
        self.assertEqual((result.cancelled, result.failed), (2, 1))
        for order in good:
            order.refresh_from_db()
            self.assertEqual(order.status, Order.Status.CANCELLED)

    def test_command_exits_with_an_error_when_an_order_failed(self):
        bad = make_order(status=Order.Status.AWAITING_SHIPMENT, created_at=NOW)
        Listing.objects.filter(pk=bad.listing_id).update(status=Listing.Status.ACTIVE)
        with self.assertLogs("apps.orders.services", level="ERROR"):
            with self.assertRaises(CommandError):
                call_command("process_order_deadlines", now="2026-12-10T12:00:00+08:00", stdout=StringIO())

    def test_empty_now_is_an_error_not_the_system_time(self):
        with self.assertRaises(CommandError):
            call_command("process_order_deadlines", now="", stdout=StringIO())


class EvidenceFileTests(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        settings = override_settings(MEDIA_ROOT=self.media.name)
        settings.enable()
        self.addCleanup(settings.disable)

    def test_evidence_is_stored_under_a_random_name(self):
        order = shipped_and_picked_up(NOW)
        dispute = open_dispute(order, order.buyer, "書況不符", [photo("寄件單 照片.PNG")], now=NOW)
        self.assertRegex(dispute.evidence.get().image.name, r"^disputes/[0-9a-f]{32}\.png$")

    def test_evidence_files_are_deleted_when_the_dispute_rolls_back(self):
        order = shipped_and_picked_up(NOW)
        with mock.patch.object(Dispute.objects, "create", side_effect=IntegrityError("boom")):
            with self.assertRaises(IntegrityError):
                open_dispute(order, order.buyer, "書況不符", [photo()], now=NOW)
        self.assertEqual([p for p in Path(self.media.name).rglob("*") if p.is_file()], [])
