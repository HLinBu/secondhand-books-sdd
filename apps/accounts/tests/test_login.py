from django.test import TestCase
from django.urls import reverse

from .factories import TEST_PASSWORD, make_user


class LoginTests(TestCase):
    """OP-03 登入（FR-003、AI-06）。"""

    url = reverse("accounts:login")

    def logged_in_user_id(self):
        return self.client.session.get("_auth_user_id")

    def test_login_page_asks_for_email(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/login.html")
        self.assertEqual(response.context["form"].fields["username"].label, "Email")

    def test_correct_email_and_password_logs_in(self):
        user = make_user(password=TEST_PASSWORD)

        response = self.client.post(self.url, {"username": user.email, "password": TEST_PASSWORD})

        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertEqual(self.logged_in_user_id(), str(user.pk))

    def test_email_is_not_case_sensitive(self):
        user = make_user(email="reader@example.com", password=TEST_PASSWORD)

        self.client.post(self.url, {"username": "Reader@Example.com", "password": TEST_PASSWORD})

        self.assertEqual(self.logged_in_user_id(), str(user.pk))

    def test_unverified_user_can_log_in(self):
        user = make_user(password=TEST_PASSWORD, email_verified=False)

        self.client.post(self.url, {"username": user.email, "password": TEST_PASSWORD})

        self.assertEqual(self.logged_in_user_id(), str(user.pk))

    def test_login_follows_safe_next_url(self):
        user = make_user(password=TEST_PASSWORD)
        profile_url = reverse("accounts:profile")

        response = self.client.post(
            f"{self.url}?next={profile_url}", {"username": user.email, "password": TEST_PASSWORD}
        )

        self.assertRedirects(response, profile_url)

    def test_login_ignores_next_url_on_another_site(self):
        user = make_user(password=TEST_PASSWORD)

        response = self.client.post(
            f"{self.url}?next=https://evil.example.com/", {"username": user.email, "password": TEST_PASSWORD}
        )

        self.assertRedirects(response, "/", fetch_redirect_response=False)

    def test_wrong_password_is_rejected(self):
        user = make_user(password=TEST_PASSWORD)

        response = self.client.post(self.url, {"username": user.email, "password": "Wrong-pass-999"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Email 或密碼不正確")
        self.assertIsNone(self.logged_in_user_id())

    def test_unknown_email_is_rejected(self):
        response = self.client.post(self.url, {"username": "nobody@example.com", "password": TEST_PASSWORD})

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.logged_in_user_id())

    def test_suspended_user_is_rejected(self):
        user = make_user(password=TEST_PASSWORD, is_active=False)

        response = self.client.post(self.url, {"username": user.email, "password": TEST_PASSWORD})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].non_field_errors())
        self.assertIsNone(self.logged_in_user_id())


class LogoutTests(TestCase):
    url = reverse("accounts:logout")

    def test_post_logs_out(self):
        self.client.force_login(make_user())

        response = self.client.post(self.url)

        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertIsNone(self.client.session.get("_auth_user_id"))

    def test_get_does_not_log_out(self):
        user = make_user()
        self.client.force_login(user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 405)
        self.assertEqual(self.client.session.get("_auth_user_id"), str(user.pk))
