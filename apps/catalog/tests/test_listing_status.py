import re
from pathlib import Path

from django.test import SimpleTestCase, TestCase

from apps.catalog.models import Listing
from apps.catalog.services import (
    InvalidListingTransition,
    mark_listing_sold,
    release_listing,
    reserve_listing,
    withdraw_active_listings_of,
    withdraw_listing,
)

from .factories import make_listing, make_user

Status = Listing.Status
APPS_DIR = Path(__file__).resolve().parents[2]


class ListingStatusTransitionTests(TestCase):
    """data-model「刊登狀態轉換」只由 catalog.services 執行（HW5 design review #3）。"""

    def test_reserve_listing_only_succeeds_once(self):
        listing = make_listing(status=Status.ACTIVE)
        self.assertTrue(reserve_listing(listing.pk))
        self.assertFalse(reserve_listing(listing.pk))
        listing.refresh_from_db()
        self.assertEqual(listing.status, Status.RESERVED)

    def test_reserve_rejects_listing_that_is_not_active(self):
        for status in [Status.RESERVED, Status.SOLD, Status.WITHDRAWN]:
            with self.subTest(status=status):
                listing = make_listing(status=status)
                self.assertFalse(reserve_listing(listing.pk))
                listing.refresh_from_db()
                self.assertEqual(listing.status, status)

    def test_release_returns_reserved_listing_to_active(self):
        listing = make_listing(status=Status.RESERVED)
        release_listing(listing)
        self.assertEqual(listing.status, Status.ACTIVE)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Status.ACTIVE)

    def test_release_rejects_listing_that_is_not_reserved(self):
        listing = make_listing(status=Status.SOLD)
        with self.assertRaises(InvalidListingTransition):
            release_listing(listing)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Status.SOLD)

    def test_mark_sold_requires_reserved_listing(self):
        listing = make_listing(status=Status.RESERVED)
        mark_listing_sold(listing)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Status.SOLD)
        with self.assertRaises(InvalidListingTransition):
            mark_listing_sold(make_listing(status=Status.ACTIVE))

    def test_withdraw_only_allowed_while_active(self):
        listing = make_listing(status=Status.ACTIVE)
        withdraw_listing(listing)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Status.WITHDRAWN)
        for status in [Status.RESERVED, Status.SOLD, Status.WITHDRAWN]:
            with self.subTest(status=status):
                with self.assertRaises(InvalidListingTransition):
                    withdraw_listing(make_listing(status=status))

    def test_stale_instance_cannot_overwrite_a_newer_status(self):
        listing = make_listing(status=Status.ACTIVE)
        stale = Listing.objects.get(pk=listing.pk)
        self.assertTrue(reserve_listing(listing.pk))
        with self.assertRaises(InvalidListingTransition):
            withdraw_listing(stale)  # stale 還以為是上架中
        listing.refresh_from_db()
        self.assertEqual(listing.status, Status.RESERVED)

    def test_withdraw_active_listings_of_seller_leaves_other_statuses(self):
        seller = make_user()
        active = make_listing(seller=seller, status=Status.ACTIVE)
        sold = make_listing(seller=seller, status=Status.SOLD)
        other = make_listing(status=Status.ACTIVE)
        self.assertEqual(withdraw_active_listings_of(seller), 1)
        for listing, expected in [
            (active, Status.WITHDRAWN),
            (sold, Status.SOLD),
            (other, Status.ACTIVE),
        ]:
            listing.refresh_from_db()
            self.assertEqual(listing.status, expected)


class ListingStatusIsHiddenFromOtherAppsTests(SimpleTestCase):
    """其他 app 不認識 Listing 的狀態代碼，也不直接寫入 Listing.status。"""

    def test_other_apps_do_not_touch_listing_status(self):
        pattern = re.compile(r"Listing\.Status|listing\.status\s*=[^=]|Listing\.objects\.[^\n]*update\(")
        for app in ["accounts", "orders", "backoffice"]:
            for path in (APPS_DIR / app).rglob("*.py"):
                if "tests" in path.parts or "migrations" in path.parts:
                    continue
                with self.subTest(path=f"{app}/{path.name}"):
                    self.assertIsNone(pattern.search(path.read_text("utf-8")))
