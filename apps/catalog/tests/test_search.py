from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.catalog.models import Book, Listing

from .factories import make_book, make_listing

Status = Listing.Status


class SearchTests(TestCase):
    """OP-10 搜尋、OP-11 篩選（FR-011、FR-012、Q-01）。不需登入。"""

    @classmethod
    def setUpTestData(cls):
        cls.url = reverse("catalog:home")
        cls.algorithms = make_listing(
            book=make_book(
                isbn="9780000066001", title="演算法導論", author="林大同", category=Book.Category.COMPUTING
            ),
            price=500,
        )
        cls.novel = make_listing(
            book=make_book(isbn="9780000066002", title="山間的旅人", author="張曉風華", category=Book.Category.FICTION),
            price=120,
        )
        cls.english = make_listing(
            book=make_book(isbn="9780000066003", title="英文文法入門", author="李安娜", category=Book.Category.LANGUAGE),
            price=300,
        )

    def search(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return list(response.context["listings"])

    def test_title_partial_match(self):
        self.assertEqual(self.search(q="演算法"), [self.algorithms])

    def test_author_partial_match(self):
        self.assertEqual(self.search(q="曉風"), [self.novel])

    def test_isbn_exact_match(self):
        self.assertEqual(self.search(q="9780000066003"), [self.english])
        self.assertEqual(self.search(q="978-0-0000-6600-3"), [self.english])

    def test_isbn_partial_does_not_match(self):
        self.assertEqual(self.search(q="97800000660"), [])

    def test_no_match_shows_empty_result(self):
        response = self.client.get(self.url, {"q": "不存在的書"})

        self.assertEqual(list(response.context["listings"]), [])
        self.assertContains(response, "找不到符合的刊登")
        self.assertNotContains(response, "演算法導論")

    def test_category_filter(self):
        self.assertEqual(self.search(category=Book.Category.FICTION), [self.novel])

    def test_min_price_filter(self):
        self.assertCountEqual(self.search(min_price=300), [self.algorithms, self.english])

    def test_max_price_filter(self):
        self.assertCountEqual(self.search(max_price=300), [self.novel, self.english])

    def test_price_range_filter(self):
        self.assertEqual(self.search(min_price=200, max_price=400), [self.english])

    def test_search_and_filters_combine(self):
        cheap_copy = make_listing(book=self.algorithms.book, price=200)

        self.assertEqual(self.search(q="演算法", max_price=300), [cheap_copy])
        self.assertEqual(self.search(q="演算法", category=Book.Category.FICTION), [])

    def test_invalid_filter_input_is_ignored(self):
        for params in [
            {"min_price": "abc"},
            {"max_price": "12.5"},
            {"min_price": "-1"},
            {"category": "no-such-category"},
        ]:
            with self.subTest(params=params):
                self.assertEqual(len(self.search(**params)), 3)

    def test_absurdly_large_price_does_not_break_the_page(self):
        self.assertEqual(self.search(min_price="9" * 40), [])
        self.assertEqual(len(self.search(max_price="9" * 40)), 3)

    def test_valid_filter_still_applies_next_to_an_invalid_one(self):
        self.assertEqual(self.search(min_price="abc", max_price=200), [self.novel])

    def test_only_active_listings_are_listed(self):
        for status in [Status.RESERVED, Status.SOLD, Status.WITHDRAWN]:
            make_listing(book=self.algorithms.book, status=status)

        self.assertEqual(self.search(q="演算法"), [self.algorithms])
        self.assertEqual(len(self.search()), 3)

    def test_newest_listing_comes_first(self):
        now = timezone.now()
        older = make_listing(book=self.novel.book, created_at=now - timedelta(days=2))
        newest = make_listing(book=self.novel.book, created_at=now + timedelta(minutes=1))

        results = self.search(q="山間")

        self.assertEqual(results[0], newest)
        self.assertEqual(results[-1], older)

    def test_home_without_query_shows_latest_listings(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "讓好書找到下一位讀者")
        for title in ["演算法導論", "山間的旅人", "英文文法入門"]:
            self.assertContains(response, title)
        self.assertContains(response, reverse("catalog:listing_detail", args=[self.novel.pk]))

    def test_search_keeps_the_keyword_in_the_form(self):
        response = self.client.get(self.url, {"q": "演算法"})

        self.assertContains(response, 'value="演算法"')

    def test_listing_of_deleted_seller_does_not_break_the_page(self):
        make_listing(seller=None, book=make_book(title="賣家已刪除帳號的書"))

        response = self.client.get(self.url, {"q": "賣家已刪除"})

        self.assertContains(response, "賣家已刪除帳號的書")
        self.assertContains(response, "已刪除的使用者")

    def test_long_result_list_is_paginated(self):
        for _ in range(15):
            make_listing(book=self.english.book)

        first = self.client.get(self.url, {"q": "英文"})
        second = self.client.get(self.url, {"q": "英文", "page": 2})

        self.assertEqual(len(first.context["listings"]), 12)
        self.assertEqual(len(second.context["listings"]), 4)
        self.assertContains(first, "page=2")
        # 頁碼不合理時不出錯，停在最後一頁
        self.assertEqual(self.client.get(self.url, {"q": "英文", "page": "999"}).status_code, 200)
        self.assertEqual(self.client.get(self.url, {"q": "英文", "page": "x"}).status_code, 200)
