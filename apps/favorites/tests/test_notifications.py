"""OP-30 到貨通知、OP-31 查看站內通知（FR-033、AI-07），以及導覽列的未讀通知數。

到貨通知用 catalog 的 create_listing() 端到端測試：上架成功後送出 listing_published，
favorites 的 receiver 在同一個交易內建立通知（HW5 design review #9）。
"""

import shutil
import tempfile

from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.accounts.tests.factories import make_user
from apps.catalog.models import Book
from apps.catalog.services import create_listing
from apps.catalog.tests.factories import make_book, make_listing
from apps.catalog.tests.test_validators import make_image
from apps.favorites import services
from apps.favorites.context_processors import unread_notifications
from apps.favorites.models import Notification

TEMP_MEDIA = tempfile.mkdtemp()
LOGIN_URL = "/accounts/login/"


def tearDownModule():
    shutil.rmtree(TEMP_MEDIA, ignore_errors=True)


def publish(seller, book, price=250):
    """賣家上架一本既有書目的新刊登（OP-07）。"""
    return create_listing(
        seller,
        book.isbn,
        {},
        {"condition_note": "書況良好", "price": price},
        [make_image("PNG", "photo.png")],
    )


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class ArrivalNotificationTests(TestCase):
    """OP-30：有新刊登上架時，為每位開啟通知的收藏者建立一則站內通知。"""

    def setUp(self):
        self.book = make_book(title="演算法筆記")
        self.seller = make_user()

    def test_each_favoriter_with_notification_on_gets_exactly_one(self):
        first, second = make_user(), make_user()
        services.add_favorite(first, self.book)
        services.add_favorite(second, self.book)

        listing = publish(self.seller, self.book, price=1280)

        for user in [first, second]:
            notifications = Notification.objects.filter(recipient=user)
            self.assertEqual(notifications.count(), 1)
            notification = notifications.get()
            self.assertEqual(notification.listing, listing)
            self.assertFalse(notification.is_read)
            self.assertEqual(notification.content, "你收藏的《演算法筆記》有新的刊登，售價 1,280 元")
        self.assertEqual(Notification.objects.count(), 2)

    def test_favoriter_with_notification_off_gets_nothing(self):
        services.add_favorite(make_user(), self.book, notify=False)

        publish(self.seller, self.book)

        self.assertFalse(Notification.objects.exists())

    def test_seller_who_favorited_the_book_is_not_notified_of_own_listing(self):
        services.add_favorite(self.seller, self.book)

        publish(self.seller, self.book)

        self.assertFalse(Notification.objects.exists())

    def test_favoriters_of_other_books_get_nothing(self):
        services.add_favorite(make_user(), make_book())

        publish(self.seller, self.book)

        self.assertFalse(Notification.objects.exists())

    def test_new_book_created_by_listing_has_no_favoriters(self):
        create_listing(
            self.seller,
            "9780000099001",
            {"title": "全新書目", "author": "測試作者", "publisher": "測試出版社", "category": Book.Category.OTHER},
            {"condition_note": "全新", "price": 100},
            [make_image("PNG", "photo.png")],
        )

        self.assertFalse(Notification.objects.exists())

    def test_every_new_listing_creates_a_new_notification(self):
        user = make_user()
        services.add_favorite(user, self.book)

        publish(self.seller, self.book)
        publish(make_user(), self.book)

        self.assertEqual(Notification.objects.filter(recipient=user).count(), 2)


class UnreadCountTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.book = make_book()
        services.add_favorite(self.user, self.book)

    def test_unread_count_and_mark_all_read(self):
        services.notify_favoriters(make_listing(book=self.book))
        services.notify_favoriters(make_listing(book=self.book))
        self.assertEqual(services.unread_count(self.user), 2)

        services.mark_all_read(self.user)

        self.assertEqual(services.unread_count(self.user), 0)

    def test_context_processor_gives_unread_count_to_logged_in_user(self):
        services.notify_favoriters(make_listing(book=self.book))
        request = RequestFactory().get("/")
        request.user = self.user

        context = unread_notifications(request)

        self.assertEqual(context["unread_notification_count"], 1)

    def test_context_processor_gives_nothing_to_anonymous(self):
        from django.contrib.auth.models import AnonymousUser

        request = RequestFactory().get("/")
        request.user = AnonymousUser()

        with self.assertNumQueries(0):
            self.assertEqual(unread_notifications(request), {})

    def test_nav_shows_unread_badge(self):
        services.notify_favoriters(make_listing(book=self.book))
        self.client.force_login(self.user)

        response = self.client.get(reverse("catalog:home"))

        self.assertEqual(response.context["unread_notification_count"], 1)
        self.assertContains(response, "1 則未讀通知")
        self.assertContains(response, reverse("favorites:notification_list"))
        self.assertContains(response, reverse("favorites:favorite_list"))

    def test_nav_has_no_badge_without_unread(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("catalog:home"))

        self.assertNotContains(response, "則未讀通知")


class NotificationListPageTests(TestCase):
    """OP-31：列出自己的通知，查看後標為已讀。"""

    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)
        self.url = reverse("favorites:notification_list")

    def notify(self, user, title):
        book = make_book(title=title)
        services.add_favorite(user, book)
        services.notify_favoriters(make_listing(book=book))
        return Notification.objects.get(recipient=user, listing__book=book)

    def test_lists_only_own_notifications_and_marks_them_read(self):
        mine = self.notify(self.user, "我的通知書")
        others = self.notify(make_user(), "別人的通知書")

        response = self.client.get(self.url)

        self.assertContains(response, "我的通知書")
        self.assertNotContains(response, "別人的通知書")
        # 這次打開時還是未讀，頁面要標示出來；之後就變成已讀
        self.assertEqual([n.pk for n in response.context["notifications"]], [mine.pk])
        self.assertFalse(response.context["notifications"][0].is_read)
        self.assertContains(response, "data-unread", count=1)
        mine.refresh_from_db()
        others.refresh_from_db()
        self.assertTrue(mine.is_read)
        self.assertFalse(others.is_read)

    def test_nav_count_is_zero_after_viewing(self):
        self.notify(self.user, "通知書")

        response = self.client.get(self.url)

        self.assertEqual(response.context["unread_notification_count"], 0)
        second = self.client.get(self.url)
        self.assertTrue(second.context["notifications"][0].is_read)
        self.assertNotContains(second, "data-unread")

    def test_links_to_the_listing(self):
        notification = self.notify(self.user, "通知書")

        response = self.client.get(self.url)

        self.assertContains(response, reverse("catalog:listing_detail", args=[notification.listing_id]))

    def test_empty_state(self):
        response = self.client.get(self.url)

        self.assertContains(response, "目前沒有通知")

    def test_anonymous_is_redirected_to_login(self):
        self.client.logout()

        response = self.client.get(self.url)

        self.assertRedirects(response, f"{LOGIN_URL}?next={self.url}", fetch_redirect_response=False)
