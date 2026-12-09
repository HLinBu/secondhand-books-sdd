"""Implement-3 程式審查找到的問題的回歸測試（docs/reviews/10-implement-3.md）。"""

from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from apps.accounts.tests.factories import make_user
from apps.catalog.models import Listing
from apps.catalog.tests.factories import make_book, make_listing
from apps.favorites.models import Favorite, Notification


class AnonymousFavoriteTests(TestCase):
    """登入逾時後才按「收藏這本書」：登入後回到原本的頁面，不是只接受 POST 的網址（405）。"""

    def test_login_redirect_returns_to_the_page_the_form_was_on(self):
        book = make_book()
        listing_url = reverse("catalog:listing_detail", args=[make_listing(book=book).pk])

        response = self.client.post(reverse("favorites:favorite_add", args=[book.isbn]), {"next": listing_url})

        location = urlparse(response["Location"])
        self.assertEqual(location.path, settings.LOGIN_URL)
        self.assertEqual(parse_qs(location.query)["next"], [listing_url])
        self.assertFalse(Favorite.objects.exists())

    def test_unsafe_next_falls_back_to_the_book_page(self):
        book = make_book()
        response = self.client.post(
            reverse("favorites:favorite_add", args=[book.isbn]), {"next": "https://evil.example.com/"}
        )
        next_url = parse_qs(urlparse(response["Location"]).query)["next"]
        self.assertEqual(next_url, [reverse("catalog:book_detail", args=[book.isbn])])


class HyphenatedIsbnTests(TestCase):
    """書籍頁接受含連字號的 ISBN，收藏也要接受。"""

    def test_favorite_with_hyphenated_isbn(self):
        user = make_user()
        self.client.force_login(user)
        book = make_book(isbn="9780000990990")

        response = self.client.post(reverse("favorites:favorite_add", args=["978-0-00-099099-0"]), {"notify": "on"})

        self.assertEqual(response.status_code, 302)
        self.assertTrue(Favorite.objects.filter(user=user, book=book).exists())


class WithdrawnListingNotificationTests(TestCase):
    """通知的刊登之後被下架：不再顯示照片與連結（已下架的刊登只有賣家看得到）。"""

    def test_withdrawn_listing_has_no_link(self):
        user = make_user()
        listing = make_listing(status=Listing.Status.WITHDRAWN)
        Notification.objects.create(recipient=user, listing=listing, content="你收藏的書有新的刊登")
        self.client.force_login(user)

        response = self.client.get(reverse("favorites:notification_list"))

        self.assertContains(response, "你收藏的書有新的刊登")
        self.assertContains(response, "這筆刊登已下架")
        self.assertNotContains(response, reverse("catalog:listing_detail", args=[listing.pk]))

    def test_active_listing_keeps_its_link(self):
        user = make_user()
        listing = make_listing()
        Notification.objects.create(recipient=user, listing=listing, content="你收藏的書有新的刊登")
        self.client.force_login(user)

        response = self.client.get(reverse("favorites:notification_list"))

        self.assertContains(response, reverse("catalog:listing_detail", args=[listing.pk]))
        self.assertNotContains(response, "這筆刊登已下架")
