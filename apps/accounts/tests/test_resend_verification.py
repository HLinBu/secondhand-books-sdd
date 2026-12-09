from django.core import mail
from django.test import TestCase
from django.urls import reverse

from .factories import make_user


class ResendVerificationTests(TestCase):
    """驗證連結過期或信件遺失時，可以重新寄送驗證信。"""

    url = reverse("accounts:resend_verification")

    def test_unverified_user_gets_a_new_link(self):
        user = make_user(email_verified=False)
        self.client.force_login(user)
        response = self.client.post(self.url)
        self.assertRedirects(response, reverse("accounts:profile"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/accounts/verify/", mail.outbox[0].body)
        self.assertContains(self.client.get(reverse("accounts:profile")), "重新寄送驗證信")

    def test_verified_user_gets_no_mail(self):
        self.client.force_login(make_user(email_verified=True))
        self.client.post(self.url)
        self.assertEqual(mail.outbox, [])

    def test_get_and_anonymous_are_refused(self):
        self.assertEqual(self.client.post(self.url).status_code, 302)  # 導向登入頁
        self.client.force_login(make_user(email_verified=False))
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(mail.outbox, [])
