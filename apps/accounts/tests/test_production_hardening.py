"""上線前的強化（docs/reviews/11-deploy-hardening.md）：
登入、註冊與驗證信的次數限制，寄信失敗時不出現 500，驗證信的內容與連結。
"""

import smtplib
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts import throttle
from apps.accounts.models import User
from apps.accounts.tests.factories import TEST_PASSWORD, make_admin, make_user

LOGIN = reverse("accounts:login")
REGISTER = reverse("accounts:register")
RESEND = reverse("accounts:resend_verification")

# 測試時預設的 cache 不保存資料（settings.py），這些測試要真的計數
LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "hardening-tests"}}


def registration(email, nickname="新使用者"):
    return {"email": email, "nickname": nickname, "password1": TEST_PASSWORD, "password2": TEST_PASSWORD}


class CacheTestCase(TestCase):
    def setUp(self):
        settings = override_settings(CACHES=LOCMEM)
        settings.enable()
        self.addCleanup(settings.disable)
        cache.clear()
        self.addCleanup(cache.clear)


class LoginThrottleTests(CacheTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user(email="throttle@example.com", password=TEST_PASSWORD)

    def fail(self, times, email="throttle@example.com", **extra):
        for _ in range(times):
            self.client.post(LOGIN, {"username": email, "password": "wrong-password"}, **extra)

    def test_locked_after_five_failures_even_with_the_right_password(self):
        self.fail(throttle.MAX_FAILURES)
        response = self.client.post(LOGIN, {"username": "throttle@example.com", "password": TEST_PASSWORD})
        self.assertContains(response, throttle.LOCKED_MESSAGE)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_fewer_failures_still_allow_login(self):
        self.fail(throttle.MAX_FAILURES - 1)
        response = self.client.post(LOGIN, {"username": "throttle@example.com", "password": TEST_PASSWORD})
        self.assertEqual(response.status_code, 302)

    def test_successful_login_resets_the_email_count(self):
        self.fail(throttle.MAX_FAILURES - 1)
        self.client.post(LOGIN, {"username": "throttle@example.com", "password": TEST_PASSWORD})
        self.client.logout()
        self.fail(throttle.MAX_FAILURES - 1)
        response = self.client.post(LOGIN, {"username": "throttle@example.com", "password": TEST_PASSWORD})
        self.assertEqual(response.status_code, 302)

    def test_email_case_does_not_bypass_the_limit(self):
        self.fail(throttle.MAX_FAILURES, email="THROTTLE@example.com")
        self.assertTrue(throttle.is_locked("throttle@example.com"))

    def test_other_accounts_are_not_affected(self):
        make_user(email="other@example.com", password=TEST_PASSWORD)
        self.fail(throttle.MAX_FAILURES)
        response = self.client.post(LOGIN, {"username": "other@example.com", "password": TEST_PASSWORD})
        self.assertEqual(response.status_code, 302)

    def test_one_ip_spraying_many_emails_is_locked(self):
        """同一個 IP 對很多帳號各試幾次（password spraying），超過 20 次就暫停。"""
        for number in range(throttle.MAX_FAILURES_PER_IP):
            self.fail(1, email=f"sprayed{number}@example.com", REMOTE_ADDR="203.0.113.7")
        response = self.client.post(
            LOGIN, {"username": "throttle@example.com", "password": TEST_PASSWORD}, REMOTE_ADDR="203.0.113.7"
        )
        self.assertContains(response, throttle.LOCKED_MESSAGE)
        # 其他 IP 不受影響
        response = self.client.post(
            LOGIN, {"username": "throttle@example.com", "password": TEST_PASSWORD}, REMOTE_ADDR="198.51.100.1"
        )
        self.assertEqual(response.status_code, 302)

    def test_admin_login_is_also_limited(self):
        make_admin(email="boss@example.com", password=TEST_PASSWORD)
        for _ in range(throttle.MAX_FAILURES):
            self.client.post("/admin/login/", {"username": "boss@example.com", "password": "wrong-password"})
        self.client.post("/admin/login/", {"username": "boss@example.com", "password": TEST_PASSWORD})
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_cache_key_does_not_contain_the_email(self):
        self.assertNotIn("throttle@example.com", throttle._email_key("throttle@example.com"))


class ClientIpTests(TestCase):
    def request(self, **meta):
        return mock.Mock(META={"REMOTE_ADDR": "10.0.0.1", **meta})

    def test_proxy_headers_are_ignored_unless_trusted(self):
        with self.settings(TRUST_PROXY_HEADERS=False):
            self.assertEqual(throttle.client_ip(self.request(HTTP_X_REAL_IP="1.2.3.4")), "10.0.0.1")

    def test_trusted_proxy_headers(self):
        with self.settings(TRUST_PROXY_HEADERS=True):
            self.assertEqual(throttle.client_ip(self.request(HTTP_X_REAL_IP="1.2.3.4")), "1.2.3.4")
            self.assertEqual(throttle.client_ip(self.request(HTTP_X_FORWARDED_FOR="5.6.7.8, 10.0.0.2")), "5.6.7.8")


class RegistrationThrottleTests(CacheTestCase):
    def test_sixth_registration_from_one_ip_within_an_hour_is_refused(self):
        for number in range(throttle.REGISTRATIONS_PER_IP_PER_HOUR):
            self.client.post(REGISTER, registration(f"new{number}@example.com"))
        response = self.client.post(REGISTER, registration("one-more@example.com"))
        self.assertContains(response, "註冊次數過多")
        self.assertFalse(User.objects.filter(email="one-more@example.com").exists())
        self.assertEqual(len(mail.outbox), throttle.REGISTRATIONS_PER_IP_PER_HOUR)


class VerificationEmailLimitTests(CacheTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user(email_verified=False)
        self.client.force_login(self.user)

    def test_second_resend_within_a_minute_is_refused(self):
        self.client.post(RESEND)
        response = self.client.post(RESEND, follow=True)
        self.assertEqual(len(mail.outbox), 1)
        self.assertContains(response, "請稍等一分鐘")

    def test_at_most_three_emails_a_day_per_user(self):
        for _ in range(throttle.VERIFICATION_EMAILS_PER_USER_PER_DAY + 1):
            cache.delete(f"resend-verification:{self.user.pk}")  # 跳過每分鐘的間隔
            response = self.client.post(RESEND, follow=True)
        self.assertEqual(len(mail.outbox), throttle.VERIFICATION_EMAILS_PER_USER_PER_DAY)
        self.assertContains(response, "今天的驗證信已經寄太多次了")

    def test_site_wide_daily_budget(self):
        with mock.patch.object(throttle, "VERIFICATION_EMAILS_PER_DAY", 1):
            self.client.post(RESEND)
            self.client.force_login(make_user(email_verified=False))
            self.client.post(RESEND)
        self.assertEqual(len(mail.outbox), 1)


class VerificationEmailContentTests(CacheTestCase):
    def test_nickname_is_not_in_the_email(self):
        self.client.post(REGISTER, registration("phish@example.com", nickname="帳號已鎖定請到 evil.example.com"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotIn("evil.example.com", mail.outbox[0].body)

    @override_settings(SITE_URL="https://books.example.com")
    def test_link_uses_site_url(self):
        self.client.post(REGISTER, registration("site-url@example.com"))
        self.assertIn("https://books.example.com/accounts/verify/", mail.outbox[0].body)


class EmailFailureTests(CacheTestCase):
    """SMTP 連不上或帳密錯誤時，顯示原因而不是 500。"""

    def test_register_shows_a_message_and_creates_no_account(self):
        with mock.patch("apps.accounts.views.send_mail", side_effect=smtplib.SMTPAuthenticationError(535, b"no")):
            response = self.client.post(REGISTER, registration("new@example.com"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "驗證信暫時寄不出去")
        self.assertFalse(User.objects.filter(email="new@example.com").exists())

    def test_resend_shows_a_message(self):
        self.client.force_login(make_user(email_verified=False))
        with mock.patch("apps.accounts.views.send_mail", side_effect=TimeoutError()):
            response = self.client.post(RESEND, follow=True)
        self.assertContains(response, "驗證信暫時寄不出去")


class PasswordChangeTests(TestCase):
    def setUp(self):
        self.user = make_user(email="change@example.com", password=TEST_PASSWORD)
        self.url = reverse("accounts:password_change")

    def test_visitor_is_sent_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_change_requires_the_current_password(self):
        self.client.force_login(self.user)
        new_password = "Brand-new-pass-456"
        response = self.client.post(
            self.url, {"old_password": "wrong", "new_password1": new_password, "new_password2": new_password}
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(TEST_PASSWORD))

    def test_change_password(self):
        self.client.force_login(self.user)
        new_password = "Brand-new-pass-456"
        response = self.client.post(
            self.url, {"old_password": TEST_PASSWORD, "new_password1": new_password, "new_password2": new_password}
        )
        self.assertRedirects(response, reverse("accounts:profile"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
        # 目前這個裝置仍然登入
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 200)
