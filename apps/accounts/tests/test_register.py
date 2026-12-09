from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from .factories import TEST_PASSWORD, make_user

User = get_user_model()


class RegisterTests(TestCase):
    """OP-01 註冊（FR-001、FR-002、NFR-003）。"""

    url = reverse("accounts:register")

    def form_data(self, **overrides):
        data = {
            "email": "new-reader@example.com",
            "nickname": "新讀者",
            "password1": TEST_PASSWORD,
            "password2": TEST_PASSWORD,
        }
        data.update(overrides)
        return data

    def test_register_page_is_shown_to_visitors(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/register.html")

    def test_register_creates_unverified_member(self):
        response = self.client.post(self.url, self.form_data())

        self.assertRedirects(response, reverse("accounts:login"))
        user = User.objects.get(email="new-reader@example.com")
        self.assertEqual(user.nickname, "新讀者")
        self.assertEqual(user.role, User.Role.MEMBER)
        self.assertFalse(user.email_verified)
        self.assertFalse(user.is_staff)
        self.assertTrue(user.is_active)

    def test_register_sends_one_verification_email_with_link(self):
        self.client.post(self.url, self.form_data())

        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["new-reader@example.com"])
        self.assertIn("http://testserver/accounts/verify/", message.body)

    def test_password_is_stored_hashed(self):
        self.client.post(self.url, self.form_data())

        user = User.objects.get(email="new-reader@example.com")
        self.assertNotEqual(user.password, TEST_PASSWORD)
        self.assertNotIn(TEST_PASSWORD, user.password)
        self.assertTrue(user.check_password(TEST_PASSWORD))

    def test_password_is_not_in_the_verification_email(self):
        self.client.post(self.url, self.form_data())

        self.assertNotIn(TEST_PASSWORD, mail.outbox[0].body)

    def test_email_is_saved_in_lowercase(self):
        self.client.post(self.url, self.form_data(email="New-Reader@Example.com"))

        self.assertTrue(User.objects.filter(email="new-reader@example.com").exists())

    def test_duplicate_email_is_rejected(self):
        make_user(email="new-reader@example.com")

        response = self.client.post(self.url, self.form_data())

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].has_error("email"))
        self.assertEqual(User.objects.filter(email="new-reader@example.com").count(), 1)
        self.assertEqual(len(mail.outbox), 0)

    def test_duplicate_email_in_other_letter_case_is_rejected(self):
        make_user(email="new-reader@example.com")

        response = self.client.post(self.url, self.form_data(email="NEW-READER@example.com"))

        self.assertTrue(response.context["form"].has_error("email"))
        self.assertEqual(User.objects.count(), 1)

    def test_mismatched_passwords_are_rejected(self):
        response = self.client.post(self.url, self.form_data(password2="Other-pass-456"))

        self.assertTrue(response.context["form"].has_error("password2"))
        self.assertFalse(User.objects.exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_weak_password_is_rejected(self):
        response = self.client.post(self.url, self.form_data(password1="12345678", password2="12345678"))

        self.assertFalse(response.context["form"].is_valid())
        self.assertFalse(User.objects.exists())

    def test_nickname_is_required(self):
        response = self.client.post(self.url, self.form_data(nickname=""))

        self.assertTrue(response.context["form"].has_error("nickname"))
        self.assertFalse(User.objects.exists())

    def test_role_cannot_be_chosen_by_the_visitor(self):
        self.client.post(self.url, self.form_data(role="admin", email_verified="on"))

        user = User.objects.get(email="new-reader@example.com")
        self.assertEqual(user.role, User.Role.MEMBER)
        self.assertFalse(user.email_verified)
