from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Book

from .factories import make_book, make_user


class IsbnLookupTests(TestCase):
    """OP-06：依 ISBN 帶入書目（FR-006、AI-02）。"""

    def setUp(self):
        self.url = reverse("catalog:listing_create")
        self.seller = make_user()

    def test_existing_isbn_fills_in_book_data(self):
        book = make_book(
            isbn="9780000099001",
            title="資料結構導論",
            author="王小明",
            publisher="範例出版社",
            edition="三版",
            category=Book.Category.COMPUTING,
            cover="covers/sample-cover.png",
        )
        self.client.force_login(self.seller)

        response = self.client.get(self.url, {"isbn": book.isbn})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["book"], book)
        for text in ["資料結構導論", "王小明", "範例出版社", "三版", "電腦資訊", book.cover.url]:
            with self.subTest(text=text):
                self.assertContains(response, text)

    def test_isbn_typed_with_hyphens_finds_the_same_book(self):
        book = make_book(isbn="9780000099002")
        self.client.force_login(self.seller)

        response = self.client.get(self.url, {"isbn": "978-0-0000-9900-2"})

        self.assertEqual(response.context["book"], book)

    def test_unknown_isbn_asks_seller_to_fill_in_by_hand(self):
        self.client.force_login(self.seller)

        response = self.client.get(self.url, {"isbn": "9780000099003"})

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["book"])
        self.assertContains(response, "請手動填寫")
        # ISBN 已經填好，其他書目欄位留給賣家填
        self.assertEqual(response.context["book_form"]["isbn"].value(), "9780000099003")
        self.assertContains(response, 'name="title"')

    def test_page_without_isbn_shows_empty_form(self):
        self.client.force_login(self.seller)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["book"])
        self.assertNotContains(response, "請手動填寫")

    def test_anonymous_visitor_is_sent_to_login(self):
        book = make_book()

        response = self.client.get(self.url, {"isbn": book.isbn})

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_unverified_user_cannot_open_the_page(self):
        book = make_book(title="不該出現的書名")
        self.client.force_login(make_user(email_verified=False))

        response = self.client.get(self.url, {"isbn": book.isbn}, follow=True)

        self.assertContains(response, "請先完成 Email 驗證")
        self.assertNotIn("book_form", response.context)
