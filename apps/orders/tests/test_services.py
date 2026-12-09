import io
import tempfile
from unittest import mock

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError
from django.test import TestCase, override_settings
from PIL import Image

from apps.accounts.tests.factories import make_user
from apps.catalog.models import Listing
from apps.catalog.tests.factories import make_listing
from apps.orders.models import Dispute, Order, RecipientInfo, Shipment
from apps.orders.services import cancel_order, confirm, open_dispute, pickup, place_order, ship
from apps.orders.transitions import InvalidTransition

from .factories import NOW, RECIPIENT, make_order

Status = Order.Status
HOME = Shipment.Method.HOME_DELIVERY


def make_photo(name="evidence.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class PlaceOrderTests(TestCase):
    """OP-13：下單。"""

    def test_place_order_reserves_listing_and_snapshots_price(self):
        listing = make_listing(price=450)
        buyer = make_user()
        order = place_order(buyer, listing.pk, RECIPIENT, now=NOW)
        listing.refresh_from_db()
        self.assertEqual(order.status, Status.AWAITING_SHIPMENT)
        self.assertEqual(order.buyer, buyer)
        self.assertEqual(order.price, 450)
        self.assertEqual(order.created_at, NOW)
        self.assertEqual(order.recipient_info_for(buyer), RECIPIENT)
        self.assertEqual(listing.status, Listing.Status.RESERVED)

    def test_order_seller_always_matches_listing_seller(self):
        listing = make_listing()
        order = place_order(make_user(), listing.pk, RECIPIENT, now=NOW)
        self.assertEqual(order.seller, listing.seller)

    def test_place_order_uses_can_trade(self):
        """design review #10：service 和 decorator 共用同一條規則。"""
        listing = make_listing()
        with self.assertRaises(PermissionDenied):
            place_order(make_user(email_verified=False), listing.pk, RECIPIENT, now=NOW)
        with mock.patch("apps.accounts.models.User.can_trade", new=False):
            with self.assertRaises(PermissionDenied):
                place_order(make_user(), listing.pk, RECIPIENT, now=NOW)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.ACTIVE)
        self.assertFalse(Order.objects.exists())

    def test_seller_cannot_order_own_listing(self):
        listing = make_listing()
        with self.assertRaises(ValidationError):
            place_order(listing.seller, listing.pk, RECIPIENT, now=NOW)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.ACTIVE)

    def test_listing_can_only_be_ordered_once(self):
        listing = make_listing()
        place_order(make_user(), listing.pk, RECIPIENT, now=NOW)
        with self.assertRaises(ValidationError):
            place_order(make_user(), listing.pk, RECIPIENT, now=NOW)
        self.assertEqual(Order.objects.filter(listing=listing).count(), 1)

    def test_listing_that_is_not_active_is_rejected(self):
        for status in [Listing.Status.RESERVED, Listing.Status.SOLD, Listing.Status.WITHDRAWN]:
            with self.subTest(status=status):
                listing = make_listing(status=status)
                with self.assertRaises(ValidationError):
                    place_order(make_user(), listing.pk, RECIPIENT, now=NOW)

    def test_missing_recipient_field_leaves_listing_active(self):
        listing = make_listing()
        incomplete = RecipientInfo(name="測試收件人", phone="", address_or_store="測試門市")
        with self.assertRaises(ValidationError):
            place_order(make_user(), listing.pk, incomplete, now=NOW)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.ACTIVE)
        self.assertFalse(Order.objects.exists())


class FulfilmentTests(TestCase):
    """OP-14 至 OP-16，以及 design review #7：service 擁有交易邊界。"""

    def test_ship_creates_shipment_and_moves_order(self):
        order = make_order(status=Status.AWAITING_SHIPMENT)
        shipment = ship(order, order.seller, method=HOME, tracking_number="TEST-0001", now=NOW)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.SHIPPING)
        self.assertEqual(shipment.status, Shipment.Status.SHIPPED)
        self.assertEqual(shipment.shipped_at, NOW)

    def test_ship_rolls_back_status_when_shipment_cannot_be_created(self):
        order = make_order(status=Status.AWAITING_SHIPMENT)
        with self.assertRaises(ValidationError):
            ship(order, order.seller, method=HOME, tracking_number="", now=NOW)
        self.assertEqual(order.status, Status.AWAITING_SHIPMENT)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.AWAITING_SHIPMENT)
        self.assertFalse(Shipment.objects.filter(order=order).exists())

    def test_ship_rolls_back_status_when_database_rejects_shipment(self):
        order = make_order(status=Status.AWAITING_SHIPMENT)
        with mock.patch.object(Shipment, "save", side_effect=DatabaseError("boom")):
            with self.assertRaises(DatabaseError):
                ship(order, order.seller, method=HOME, tracking_number="TEST-0001", now=NOW)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.AWAITING_SHIPMENT)
        self.assertFalse(Shipment.objects.filter(order=order).exists())

    def test_only_the_seller_can_ship(self):
        order = make_order(status=Status.AWAITING_SHIPMENT)
        for user in [order.buyer, make_user()]:
            with self.subTest(user=user):
                with self.assertRaises(PermissionDenied):
                    ship(order, user, method=HOME, tracking_number="TEST-0001", now=NOW)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.AWAITING_SHIPMENT)

    def test_pickup_then_confirm_completes_order_and_sells_listing(self):
        order = make_order(status=Status.AWAITING_SHIPMENT)
        ship(order, order.seller, method=HOME, tracking_number="TEST-0001", now=NOW)
        pickup(order, order.buyer, now=NOW)
        order.shipment.refresh_from_db()
        self.assertEqual(order.status, Status.AWAITING_CONFIRMATION)
        self.assertEqual(order.shipment.status, Shipment.Status.PICKED_UP)
        self.assertEqual(order.shipment.picked_up_at, NOW)

        confirm(order, order.buyer, now=NOW)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.COMPLETED)
        self.assertEqual(order.completed_at, NOW)
        self.assertEqual(order.listing.status, Listing.Status.SOLD)

    def test_seller_cannot_pickup_or_confirm(self):
        order = make_order(status=Status.SHIPPING)
        with self.assertRaises(PermissionDenied):
            pickup(order, order.seller, now=NOW)
        order = make_order(status=Status.AWAITING_CONFIRMATION)
        with self.assertRaises(PermissionDenied):
            confirm(order, order.seller, now=NOW)


class CancelOrderTests(TestCase):
    """OP-19：出貨前取消，取消原因由「誰取消」決定。"""

    def test_buyer_and_seller_cancel_with_their_own_reason(self):
        cases = [
            ("buyer", Order.CancelReason.BUYER_BEFORE_SHIPMENT),
            ("seller", Order.CancelReason.SELLER_BEFORE_SHIPMENT),
        ]
        for role, reason in cases:
            with self.subTest(role=role):
                order = make_order(status=Status.AWAITING_SHIPMENT)
                cancel_order(order, getattr(order, role), now=NOW)
                order.refresh_from_db()
                self.assertEqual(order.status, Status.CANCELLED)
                self.assertEqual(order.cancel_reason, reason)
                self.assertEqual(order.cancelled_at, NOW)
                self.assertEqual(order.listing.status, Listing.Status.ACTIVE)

    def test_cannot_cancel_after_shipment(self):
        order = make_order(status=Status.SHIPPING)
        with self.assertRaises(InvalidTransition):
            cancel_order(order, order.buyer, now=NOW)

    def test_outsider_cannot_cancel(self):
        order = make_order(status=Status.AWAITING_SHIPMENT)
        with self.assertRaises(PermissionDenied):
            cancel_order(order, make_user(), now=NOW)


class OpenDisputeTests(TestCase):
    """OP-20：提出爭議。爭議、證據與訂單狀態在同一個交易內建立。"""

    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)

    def test_buyer_opens_dispute_with_evidence(self):
        order = make_order(status=Status.AWAITING_CONFIRMATION)
        dispute = open_dispute(order, order.buyer, "書況與描述不符", [make_photo()], now=NOW)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.DISPUTED)
        self.assertEqual(dispute.evidence.count(), 1)
        self.assertEqual(dispute.ruling, "")

    def test_invalid_evidence_leaves_order_unchanged(self):
        order = make_order(status=Status.AWAITING_CONFIRMATION)
        not_an_image = SimpleUploadedFile("fake.jpg", b"not an image", content_type="image/jpeg")
        for photos in [[], [make_photo()] * 6, [not_an_image]]:
            with self.subTest(count=len(photos)):
                with self.assertRaises(ValidationError):
                    open_dispute(order, order.buyer, "書況與描述不符", photos, now=NOW)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.AWAITING_CONFIRMATION)
        self.assertFalse(Dispute.objects.exists())

    def test_dispute_only_from_awaiting_confirmation_and_only_by_buyer(self):
        order = make_order(status=Status.SHIPPING)
        with self.assertRaises(InvalidTransition):
            open_dispute(order, order.buyer, "書況與描述不符", [make_photo()], now=NOW)
        order = make_order(status=Status.AWAITING_CONFIRMATION)
        with self.assertRaises(PermissionDenied):
            open_dispute(order, order.seller, "書況與描述不符", [make_photo()], now=NOW)
        self.assertFalse(Dispute.objects.exists())
