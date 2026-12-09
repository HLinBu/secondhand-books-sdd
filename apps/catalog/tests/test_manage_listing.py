from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Listing
from apps.catalog.services import ListingNotEditable, reserve_listing, update_listing

from .factories import make_book, make_listing, make_user

Status = Listing.Status
NOT_ACTIVE = [Status.RESERVED, Status.SOLD, Status.WITHDRAWN]


class MyListingsTests(TestCase):
    """我的刊登：/listings/mine/（登入）。"""

    def setUp(self):
        self.url = reverse("catalog:listing_mine")

    def test_lists_only_my_own_listings_in_every_status(self):
        seller = make_user()
        make_listing(seller=seller, book=make_book(title="我上架中的書"))
        make_listing(seller=seller, book=make_book(title="我賣掉的書"), status=Status.SOLD)
        make_listing(book=make_book(title="別人的書"))
        self.client.force_login(seller)

        response = self.client.get(self.url)

        self.assertContains(response, "我上架中的書")
        self.assertContains(response, "我賣掉的書")
        self.assertNotContains(response, "別人的書")

    def test_anonymous_visitor_is_sent_to_login(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])


class EditListingTests(TestCase):
    """OP-08：修改刊登，只允許本人且狀態為「上架中」（FR-010、AI-03）。"""

    NEW_DATA = {"condition_note": "補充：書背有輕微泛黃", "price": 180}

    def setUp(self):
        self.seller = make_user()

    def make_own_listing(self, **fields):
        listing = make_listing(seller=self.seller, condition_note="原本的書況", price=300, **fields)
        return listing, reverse("catalog:listing_edit", args=[listing.pk])

    def assert_unchanged(self, listing, status=Status.ACTIVE):
        listing.refresh_from_db()
        self.assertEqual(listing.condition_note, "原本的書況")
        self.assertEqual(listing.price, 300)
        self.assertEqual(listing.status, status)

    def test_seller_edits_own_active_listing(self):
        listing, url = self.make_own_listing()
        self.client.force_login(self.seller)

        self.assertContains(self.client.get(url), "原本的書況")
        response = self.client.post(url, self.NEW_DATA, follow=True)

        self.assertRedirects(response, reverse("catalog:listing_mine"))
        self.assertContains(response, "刊登已更新")
        listing.refresh_from_db()
        self.assertEqual(listing.condition_note, "補充：書背有輕微泛黃")
        self.assertEqual(listing.price, 180)
        self.assertEqual(listing.status, Status.ACTIVE)

    def test_listing_that_is_not_active_cannot_be_edited(self):
        self.client.force_login(self.seller)
        for status in NOT_ACTIVE:
            with self.subTest(status=status):
                listing, url = self.make_own_listing(status=status)

                response = self.client.post(url, self.NEW_DATA, follow=True)

                self.assert_unchanged(listing, status)
                self.assertContains(response, "只有「上架中」的刊登可以修改")
                # 連修改頁也不開放
                self.assertRedirects(self.client.get(url), reverse("catalog:listing_mine"))

    def test_other_user_gets_no_permission(self):
        listing, url = self.make_own_listing()
        self.client.force_login(make_user())

        self.assertContains(self.client.get(url), "沒有權限", status_code=403)
        self.assertContains(self.client.post(url, self.NEW_DATA), "沒有權限", status_code=403)
        self.assert_unchanged(listing)

    def test_anonymous_visitor_is_sent_to_login(self):
        listing, url = self.make_own_listing()

        response = self.client.post(url, self.NEW_DATA)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])
        self.assert_unchanged(listing)

    def test_invalid_price_is_rejected(self):
        listing, url = self.make_own_listing()
        self.client.force_login(self.seller)
        for price in ["0", "12.5", "abc"]:
            with self.subTest(price=price):
                response = self.client.post(url, {**self.NEW_DATA, "price": price})

                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["listing_form"].errors["price"])
                self.assert_unchanged(listing)

    def test_edit_does_not_overwrite_a_listing_reserved_in_the_meantime(self):
        """賣家開著修改頁時有人下單：修改不成立，狀態也不會被舊資料蓋回去（research R-03）。"""
        listing, _ = self.make_own_listing()
        stale = Listing.objects.get(pk=listing.pk)
        self.assertTrue(reserve_listing(listing.pk))

        with self.assertRaises(ListingNotEditable):
            update_listing(stale, **self.NEW_DATA)

        self.assert_unchanged(listing, Status.RESERVED)

    def test_update_listing_rejects_price_below_one(self):
        listing, _ = self.make_own_listing()

        with self.assertRaises(ValidationError):
            update_listing(listing, condition_note="新的書況", price=0)

        self.assert_unchanged(listing)


class WithdrawListingTests(TestCase):
    """OP-09：下架刊登，只允許本人且狀態為「上架中」（FR-010、AI-03）。"""

    def setUp(self):
        self.seller = make_user()

    def make_own_listing(self, **fields):
        listing = make_listing(seller=self.seller, **fields)
        return listing, reverse("catalog:listing_withdraw", args=[listing.pk])

    def assert_status(self, listing, status):
        listing.refresh_from_db()
        self.assertEqual(listing.status, status)

    def test_seller_withdraws_own_active_listing(self):
        listing, url = self.make_own_listing(book=make_book(title="準備下架的書"))
        self.client.force_login(self.seller)

        # GET 只顯示確認頁，不改資料
        self.assertContains(self.client.get(url), "準備下架的書")
        self.assert_status(listing, Status.ACTIVE)

        response = self.client.post(url, follow=True)

        self.assertRedirects(response, reverse("catalog:listing_mine"))
        self.assertContains(response, "刊登已下架")
        self.assert_status(listing, Status.WITHDRAWN)

    def test_listing_that_is_not_active_cannot_be_withdrawn(self):
        self.client.force_login(self.seller)
        for status in NOT_ACTIVE:
            with self.subTest(status=status):
                listing, url = self.make_own_listing(status=status)

                response = self.client.post(url, follow=True)

                self.assert_status(listing, status)
                self.assertContains(response, "只有「上架中」的刊登可以下架")

    def test_other_user_gets_no_permission(self):
        listing, url = self.make_own_listing()
        self.client.force_login(make_user())

        self.assertContains(self.client.get(url), "沒有權限", status_code=403)
        self.assertContains(self.client.post(url), "沒有權限", status_code=403)
        self.assert_status(listing, Status.ACTIVE)

    def test_anonymous_visitor_is_sent_to_login(self):
        listing, url = self.make_own_listing()

        response = self.client.post(url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])
        self.assert_status(listing, Status.ACTIVE)
