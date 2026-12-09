"""OP-29：收藏書目，並設定是否通知（FR-032）；以及「我的收藏」頁面（pages.md /favorites/）。

OP-29 的前置條件只有「已登入」，所以 Email 未驗證的使用者也可以收藏（不需要 can_trade）。
"""

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.accounts.tests.factories import make_user
from apps.catalog.tests.factories import make_book, make_listing
from apps.favorites import services
from apps.favorites.models import Favorite, Notification

LOGIN_URL = "/accounts/login/"


def add_url(book):
    return reverse("favorites:favorite_add", args=[book.isbn])


class AddFavoriteServiceTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.book = make_book()

    def test_creates_favorite_with_notification_on_by_default(self):
        favorite = services.add_favorite(self.user, self.book)

        self.assertEqual(favorite.user, self.user)
        self.assertEqual(favorite.book, self.book)
        self.assertTrue(favorite.notify)
        self.assertEqual(Favorite.objects.count(), 1)

    def test_can_favorite_with_notification_off(self):
        favorite = services.add_favorite(self.user, self.book, notify=False)

        self.assertFalse(favorite.notify)

    def test_duplicate_favorite_is_rejected(self):
        services.add_favorite(self.user, self.book)

        with self.assertRaisesMessage(ValidationError, "你已經收藏過這本書"):
            services.add_favorite(self.user, self.book, notify=False)

        favorite = Favorite.objects.get()
        self.assertTrue(favorite.notify, "重複收藏不應改到原本的設定")

    def test_two_users_can_favorite_the_same_book(self):
        services.add_favorite(self.user, self.book)
        services.add_favorite(make_user(), self.book)

        self.assertEqual(Favorite.objects.filter(book=self.book).count(), 2)


class ChangeFavoriteServiceTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.favorite = services.add_favorite(self.user, make_book())

    def test_set_notify_turns_notification_off_and_on(self):
        services.set_notify(self.favorite, False)
        self.favorite.refresh_from_db()
        self.assertFalse(self.favorite.notify)

        services.set_notify(self.favorite, True)
        self.favorite.refresh_from_db()
        self.assertTrue(self.favorite.notify)

    def test_remove_favorite(self):
        services.remove_favorite(self.favorite)

        self.assertFalse(Favorite.objects.exists())

    def test_favorites_and_notifications_are_deleted_with_the_account(self):
        """Q-02：刪除帳號時，收藏與站內通知一併刪除。"""
        listing = make_listing(book=self.favorite.book)
        services.notify_favoriters(listing)
        self.assertEqual(Notification.objects.filter(recipient=self.user).count(), 1)

        self.user.delete()

        self.assertFalse(Favorite.objects.exists())
        self.assertFalse(Notification.objects.exists())


class AddFavoritePageTests(TestCase):
    """從刊登詳情或書籍頁送出的「收藏這本書」。"""

    def setUp(self):
        self.user = make_user()
        self.book = make_book()
        self.client.force_login(self.user)

    def test_post_creates_favorite_and_returns_to_safe_next(self):
        listing = make_listing(book=self.book)
        next_url = reverse("catalog:listing_detail", args=[listing.pk])

        response = self.client.post(add_url(self.book), {"notify": "on", "next": next_url})

        self.assertRedirects(response, next_url)
        favorite = Favorite.objects.get(user=self.user, book=self.book)
        self.assertTrue(favorite.notify)

    def test_unchecked_notify_creates_favorite_without_notification(self):
        self.client.post(add_url(self.book), {})

        self.assertFalse(Favorite.objects.get(user=self.user).notify)

    def test_unsafe_next_falls_back_to_book_page(self):
        response = self.client.post(add_url(self.book), {"notify": "on", "next": "https://evil.example.com/"})

        self.assertRedirects(response, reverse("catalog:book_detail", args=[self.book.isbn]))

    def test_duplicate_shows_reason_and_keeps_one_favorite(self):
        services.add_favorite(self.user, self.book)

        response = self.client.post(add_url(self.book), {"notify": "on"}, follow=True)

        self.assertContains(response, "你已經收藏過這本書")
        self.assertEqual(Favorite.objects.count(), 1)

    def test_unverified_user_can_favorite(self):
        """OP-29 只要求已登入；收藏不是交易，不檢查 Email 是否驗證。"""
        unverified = make_user(email_verified=False)
        self.client.force_login(unverified)

        self.client.post(add_url(self.book), {"notify": "on"})

        self.assertTrue(Favorite.objects.filter(user=unverified).exists())

    def test_get_is_not_allowed(self):
        response = self.client.get(add_url(self.book))

        self.assertEqual(response.status_code, 405)
        self.assertFalse(Favorite.objects.exists())

    def test_unknown_book_is_404(self):
        response = self.client.post(reverse("favorites:favorite_add", args=["9789999999999"]))

        self.assertEqual(response.status_code, 404)

    def test_anonymous_is_redirected_to_login(self):
        self.client.logout()

        response = self.client.post(add_url(self.book), {"notify": "on"})

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(LOGIN_URL))
        self.assertFalse(Favorite.objects.exists())


class FavoriteListPageTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)
        self.url = reverse("favorites:favorite_list")

    def test_lists_only_own_favorites(self):
        mine = services.add_favorite(self.user, make_book(title="我收藏的書"))
        services.add_favorite(make_user(), make_book(title="別人收藏的書"))

        response = self.client.get(self.url)

        self.assertContains(response, "我收藏的書")
        self.assertNotContains(response, "別人收藏的書")
        self.assertEqual(list(response.context["favorites"]), [mine])

    def test_empty_state(self):
        response = self.client.get(self.url)

        self.assertContains(response, "你還沒有收藏任何書")

    def test_toggle_notify(self):
        favorite = services.add_favorite(self.user, make_book())
        toggle_url = reverse("favorites:favorite_notify", args=[favorite.pk])

        response = self.client.post(toggle_url, {"notify": "off"})
        self.assertRedirects(response, self.url)
        favorite.refresh_from_db()
        self.assertFalse(favorite.notify)

        self.client.post(toggle_url, {"notify": "on"})
        favorite.refresh_from_db()
        self.assertTrue(favorite.notify)

    def test_remove(self):
        favorite = services.add_favorite(self.user, make_book())

        response = self.client.post(reverse("favorites:favorite_remove", args=[favorite.pk]))

        self.assertRedirects(response, self.url)
        self.assertFalse(Favorite.objects.exists())

    def test_cannot_change_someone_elses_favorite(self):
        other = services.add_favorite(make_user(), make_book())

        toggle = self.client.post(reverse("favorites:favorite_notify", args=[other.pk]), {"notify": "off"})
        remove = self.client.post(reverse("favorites:favorite_remove", args=[other.pk]))

        self.assertEqual(toggle.status_code, 404)
        self.assertEqual(remove.status_code, 404)
        other.refresh_from_db()
        self.assertTrue(other.notify)

    def test_mutations_are_post_only(self):
        favorite = services.add_favorite(self.user, make_book())

        for name in ["favorite_notify", "favorite_remove"]:
            with self.subTest(name=name):
                response = self.client.get(reverse(f"favorites:{name}", args=[favorite.pk]))
                self.assertEqual(response.status_code, 405)
        self.assertTrue(Favorite.objects.filter(pk=favorite.pk, notify=True).exists())

    def test_anonymous_is_redirected_to_login(self):
        self.client.logout()

        response = self.client.get(self.url)

        self.assertRedirects(response, f"{LOGIN_URL}?next={self.url}", fetch_redirect_response=False)


class FavoriteButtonTests(TestCase):
    """刊登詳情與書籍頁上的「收藏這本書」按鈕。"""

    def setUp(self):
        self.book = make_book()
        self.listing = make_listing(book=self.book)
        self.pages = {
            "book": reverse("catalog:book_detail", args=[self.book.isbn]),
            "listing": reverse("catalog:listing_detail", args=[self.listing.pk]),
        }

    def test_logged_in_user_sees_favorite_form(self):
        self.client.force_login(make_user())

        for name, url in self.pages.items():
            with self.subTest(page=name):
                response = self.client.get(url)
                self.assertContains(response, f'action="{add_url(self.book)}"')
                self.assertContains(response, "收藏這本書")

    def test_favorited_user_sees_favorited_state(self):
        user = make_user()
        services.add_favorite(user, self.book)
        self.client.force_login(user)

        for name, url in self.pages.items():
            with self.subTest(page=name):
                response = self.client.get(url)
                self.assertContains(response, "已收藏")
                self.assertContains(response, reverse("favorites:favorite_list"))
                self.assertNotContains(response, f'action="{add_url(self.book)}"')

    def test_anonymous_sees_login_link(self):
        for name, url in self.pages.items():
            with self.subTest(page=name):
                response = self.client.get(url)
                self.assertContains(response, "登入後收藏")
                self.assertNotContains(response, f'action="{add_url(self.book)}"')
