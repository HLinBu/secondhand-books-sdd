from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .factories import make_user

User = get_user_model()


class DeleteRequestTests(TestCase):
    """OP-05 申請刪除帳號（FR-005）。"""

    url = reverse("accounts:delete_request")

    def test_logged_in_user_sees_confirmation_page(self):
        self.client.force_login(make_user())

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/delete_request.html")

    def test_get_does_not_record_a_request(self):
        user = make_user()
        self.client.force_login(user)

        self.client.get(self.url)

        user.refresh_from_db()
        self.assertIsNone(user.deletion_requested_at)

    def test_post_records_request_time(self):
        user = make_user()
        self.client.force_login(user)
        before = timezone.now()

        response = self.client.post(self.url)

        self.assertRedirects(response, reverse("accounts:profile"))
        user.refresh_from_db()
        self.assertIsNotNone(user.deletion_requested_at)
        self.assertGreaterEqual(user.deletion_requested_at, before)
        self.assertLessEqual(user.deletion_requested_at, timezone.now())

    def test_request_does_not_delete_or_suspend_the_account(self):
        """刪除由管理員在後台執行（OP-27），申請本身不動帳號。"""
        user = make_user()
        self.client.force_login(user)

        self.client.post(self.url)

        user.refresh_from_db()
        self.assertTrue(user.is_active)

    def test_only_the_logged_in_user_is_marked(self):
        user = make_user()
        other = make_user()
        self.client.force_login(user)

        self.client.post(self.url)

        other.refresh_from_db()
        self.assertIsNone(other.deletion_requested_at)

    def test_repeated_request_keeps_the_first_time(self):
        first_time = timezone.now() - timedelta(days=2)
        user = make_user(deletion_requested_at=first_time)
        self.client.force_login(user)

        response = self.client.post(self.url, follow=True)

        user.refresh_from_db()
        self.assertEqual(user.deletion_requested_at, first_time)
        self.assertContains(response, "已經申請過")

    def test_profile_shows_pending_request(self):
        self.client.force_login(make_user(deletion_requested_at=timezone.now()))

        response = self.client.get(reverse("accounts:profile"))

        self.assertContains(response, "已申請刪除帳號")

    def test_anonymous_visitor_cannot_request(self):
        user = make_user()

        response = self.client.post(self.url)

        self.assertRedirects(response, f"{reverse('accounts:login')}?next={self.url}")
        user.refresh_from_db()
        self.assertIsNone(user.deletion_requested_at)
        self.assertFalse(User.objects.filter(deletion_requested_at__isnull=False).exists())

    def test_anonymous_visitor_is_redirected_from_the_page(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, f"{reverse('accounts:login')}?next={self.url}")
