from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from apps.catalog.models import Book, Listing, ListingPhoto

from .factories import make_book, make_listing, make_user

Status = Listing.Status


class BookPageTests(TestCase):
    """OP-12：書籍頁顯示書目資料與該書目下的刊登（FR-013）。不需登入。"""

    @classmethod
    def setUpTestData(cls):
        cls.book = make_book(
            isbn="9780000055001",
            title="作業系統概論",
            author="周文山",
            publisher="範例出版社",
            edition="四版",
            category=Book.Category.TEXTBOOK,
            cover="covers/os-cover.png",
        )
        cls.url = reverse("catalog:book_detail", args=[cls.book.isbn])

    def test_shows_book_data(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        for text in ["作業系統概論", "周文山", "範例出版社", "四版", "教科書", "9780000055001", self.book.cover.url]:
            with self.subTest(text=text):
                self.assertContains(response, text)

    def test_shows_listings_of_this_book_only(self):
        seller = make_user(nickname="書蟲阿明")
        mine = make_listing(book=self.book, seller=seller, price=260, condition_note="九成新，無劃記")
        other = make_listing(book=make_book(title="別本書"), price=999, condition_note="別本書的書況")

        response = self.client.get(self.url)

        self.assertEqual(list(response.context["listings"]), [mine])
        for text in ["260", "九成新，無劃記", "書蟲阿明", reverse("catalog:listing_detail", args=[mine.pk])]:
            with self.subTest(text=text):
                self.assertContains(response, text)
        self.assertNotContains(response, "別本書的書況")
        self.assertNotContains(response, reverse("catalog:listing_detail", args=[other.pk]))

    def test_lists_only_active_listings_cheapest_first(self):
        expensive = make_listing(book=self.book, price=400)
        cheap = make_listing(book=self.book, price=150)
        for status in [Status.RESERVED, Status.SOLD, Status.WITHDRAWN]:
            make_listing(book=self.book, status=status)

        response = self.client.get(self.url)

        self.assertEqual(list(response.context["listings"]), [cheap, expensive])

    def test_book_without_listing_or_cover_still_renders(self):
        book = make_book(title="還沒有人賣的書")

        response = self.client.get(reverse("catalog:book_detail", args=[book.isbn]))

        self.assertContains(response, "還沒有人賣的書")
        self.assertContains(response, "目前沒有上架中的刊登")

    def test_listing_of_deleted_seller_shows_placeholder_name(self):
        make_listing(book=self.book, seller=None)

        self.assertContains(self.client.get(self.url), "已刪除的使用者")

    def test_unknown_isbn_is_not_found(self):
        response = self.client.get(reverse("catalog:book_detail", args=["9780000055999"]))

        self.assertEqual(response.status_code, 404)


class ListingDetailTests(TestCase):
    """刊登詳情：照片、書況、價格、賣家暱稱（pages.md）。不需登入。"""

    @classmethod
    def setUpTestData(cls):
        cls.seller = make_user(nickname="二手書小舖")
        cls.listing = make_listing(
            seller=cls.seller,
            book=make_book(isbn="9780000055002", title="線性代數", author="吳明哲"),
            price=320,
            condition_note="內頁有少量鉛筆筆記",
        )
        # 只需要檔名，不必真的寫出檔案
        cls.photos = [
            ListingPhoto.objects.create(listing=cls.listing, image=f"listings/detail-{number}.png")
            for number in range(2)
        ]
        cls.url = reverse("catalog:listing_detail", args=[cls.listing.pk])

    def test_anonymous_visitor_sees_photos_condition_price_and_seller(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        expected = ["線性代數", "吳明哲", "320", "內頁有少量鉛筆筆記", "二手書小舖", "上架中"]
        expected += [photo.image.url for photo in self.photos]
        expected.append(reverse("catalog:book_detail", args=["9780000055002"]))
        for text in expected:
            with self.subTest(text=text):
                self.assertContains(response, text)

    def test_anonymous_visitor_is_offered_login_not_owner_actions(self):
        response = self.client.get(self.url)

        self.assertContains(response, "/accounts/login/")
        self.assertNotContains(response, reverse("catalog:listing_edit", args=[self.listing.pk]))

    def test_seller_sees_edit_and_withdraw_instead_of_order(self):
        self.client.force_login(self.seller)

        response = self.client.get(self.url)

        self.assertContains(response, reverse("catalog:listing_edit", args=[self.listing.pk]))
        self.assertContains(response, reverse("catalog:listing_withdraw", args=[self.listing.pk]))
        self.assertNotContains(response, "下單")

    def test_other_user_sees_no_owner_actions(self):
        self.client.force_login(make_user())

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, reverse("catalog:listing_edit", args=[self.listing.pk]))
        self.assertNotContains(response, reverse("catalog:listing_withdraw", args=[self.listing.pk]))

    def test_order_button_only_for_other_users_on_active_listing(self):
        try:
            order_url = reverse("orders:order_create", args=[self.listing.pk])
        except NoReverseMatch:
            self.skipTest("orders 的下單頁（US4）還沒有加入網址")
        buyer = make_user()
        self.client.force_login(buyer)

        self.assertContains(self.client.get(self.url), order_url)

        reserved = make_listing(seller=self.seller, status=Status.RESERVED)
        response = self.client.get(reverse("catalog:listing_detail", args=[reserved.pk]))
        self.assertNotContains(response, reverse("orders:order_create", args=[reserved.pk]))

        self.client.force_login(self.seller)
        self.assertNotContains(self.client.get(self.url), order_url)

    def test_listing_that_is_not_active_shows_its_status_and_no_actions(self):
        self.client.force_login(self.seller)
        for status in [Status.RESERVED, Status.SOLD, Status.WITHDRAWN]:
            with self.subTest(status=status):
                listing = make_listing(seller=self.seller, status=status)

                response = self.client.get(reverse("catalog:listing_detail", args=[listing.pk]))

                self.assertContains(response, status.label)
                self.assertNotContains(response, reverse("catalog:listing_edit", args=[listing.pk]))

    def test_listing_of_deleted_seller_still_renders(self):
        listing = make_listing(seller=None)
        self.client.force_login(make_user())

        response = self.client.get(reverse("catalog:listing_detail", args=[listing.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "已刪除的使用者")

    def test_listing_without_photo_still_renders(self):
        listing = make_listing()

        response = self.client.get(reverse("catalog:listing_detail", args=[listing.pk]))

        self.assertEqual(response.status_code, 200)

    def test_missing_listing_is_not_found(self):
        response = self.client.get(reverse("catalog:listing_detail", args=[999999]))

        self.assertEqual(response.status_code, 404)
