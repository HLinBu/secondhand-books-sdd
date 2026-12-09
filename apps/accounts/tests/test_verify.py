import re
from datetime import datetime, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.accounts.tokens import email_verification_token

from .factories import TEST_PASSWORD, make_user


def verify_url(user, token=None):
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = token or email_verification_token.make_token(user)
    return reverse("accounts:verify", args=[uidb64, token])


class VerifyEmailTests(TestCase):
    """OP-02 驗證 Email（FR-002）。"""

    def test_valid_link_verifies_the_email(self):
        user = make_user(email_verified=False)

        response = self.client.get(verify_url(user))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/verify_result.html")
        self.assertTrue(response.context["verified"])
        user.refresh_from_db()
        self.assertTrue(user.email_verified)
        self.assertTrue(user.can_trade)

    def test_link_from_the_registration_email_verifies_the_email(self):
        self.client.post(
            reverse("accounts:register"),
            {
                "email": "new-reader@example.com",
                "nickname": "新讀者",
                "password1": TEST_PASSWORD,
                "password2": TEST_PASSWORD,
            },
        )
        link = re.search(r"http://testserver(/accounts/verify/\S+)", mail.outbox[0].body).group(1)

        response = self.client.get(link)

        self.assertTrue(response.context["verified"])
        user = get_user_model().objects.get(email="new-reader@example.com")
        self.assertTrue(user.email_verified)

    def test_tampered_token_is_rejected(self):
        user = make_user(email_verified=False)

        response = self.client.get(verify_url(user, token="abc123-notavalidtoken"))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["verified"])
        user.refresh_from_db()
        self.assertFalse(user.email_verified)

    def test_token_of_another_user_is_rejected(self):
        user = make_user(email_verified=False)
        other = make_user(email_verified=False)

        response = self.client.get(verify_url(user, token=email_verification_token.make_token(other)))

        self.assertFalse(response.context["verified"])
        user.refresh_from_db()
        self.assertFalse(user.email_verified)

    def test_unknown_user_is_rejected(self):
        user = make_user(email_verified=False)
        url = verify_url(user)
        user.delete()

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["verified"])

    def test_malformed_uid_is_rejected(self):
        user = make_user(email_verified=False)
        token = email_verification_token.make_token(user)

        response = self.client.get(reverse("accounts:verify", args=["not-base64!", token]))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["verified"])

    def test_expired_link_is_rejected(self):
        user = make_user(email_verified=False)
        url = verify_url(user)

        later = datetime.now() + timedelta(days=30)
        with mock.patch.object(email_verification_token, "_now", return_value=later):
            response = self.client.get(url)

        self.assertFalse(response.context["verified"])
        user.refresh_from_db()
        self.assertFalse(user.email_verified)

    def test_link_cannot_be_used_twice(self):
        user = make_user(email_verified=False)
        url = verify_url(user)
        self.client.get(url)

        response = self.client.get(url)

        self.assertFalse(response.context["verified"])
        user.refresh_from_db()
        self.assertTrue(user.email_verified)

    def test_link_stops_working_after_the_email_changes(self):
        user = make_user(email_verified=False)
        url = verify_url(user)
        user.email = "changed@example.com"
        user.save()

        response = self.client.get(url)

        self.assertFalse(response.context["verified"])

    def test_link_still_works_after_logging_in(self):
        """未驗證的帳號可以先登入（OP-03 不要求已驗證），登入後連結仍然有效。"""
        user = make_user(password=TEST_PASSWORD, email_verified=False)
        url = verify_url(user)
        self.client.login(email=user.email, password=TEST_PASSWORD)

        response = self.client.get(url)

        self.assertTrue(response.context["verified"])
