from django.test import TestCase
from django.urls import reverse

from .factories import make_user


class ProfileTests(TestCase):
    """OP-04 查看與修改個人檔案（FR-003、FR-004）。"""

    url = reverse("accounts:profile")

    def test_logged_in_user_sees_own_profile(self):
        user = make_user(nickname="愛書人")
        self.client.force_login(user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/profile.html")
        self.assertContains(response, user.email)
        self.assertEqual(response.context["form"].initial["nickname"], "愛書人")

    def test_profile_shows_no_rating_text_when_user_has_no_reviews(self):
        self.client.force_login(make_user())

        response = self.client.get(self.url)

        self.assertContains(response, "尚無評價")

    def test_unverified_user_is_told_to_verify(self):
        self.client.force_login(make_user(email_verified=False))

        response = self.client.get(self.url)

        self.assertContains(response, "尚未驗證")

    def test_user_can_change_nickname(self):
        user = make_user(nickname="舊暱稱")
        self.client.force_login(user)

        response = self.client.post(self.url, {"nickname": "新暱稱"})

        self.assertRedirects(response, self.url)
        user.refresh_from_db()
        self.assertEqual(user.nickname, "新暱稱")

    def test_empty_nickname_is_rejected(self):
        user = make_user(nickname="舊暱稱")
        self.client.force_login(user)

        response = self.client.post(self.url, {"nickname": "   "})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].has_error("nickname"))
        user.refresh_from_db()
        self.assertEqual(user.nickname, "舊暱稱")

    def test_profile_form_only_changes_nickname(self):
        user = make_user(email="reader@example.com", email_verified=False)
        self.client.force_login(user)

        self.client.post(
            self.url,
            {"nickname": "新暱稱", "email": "other@example.com", "role": "admin", "email_verified": "on"},
        )

        user.refresh_from_db()
        self.assertEqual(user.nickname, "新暱稱")
        self.assertEqual(user.email, "reader@example.com")
        self.assertEqual(user.role, user.Role.MEMBER)
        self.assertFalse(user.email_verified)

    def test_anonymous_visitor_is_redirected_to_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, f"{reverse('accounts:login')}?next={self.url}")

    def test_anonymous_visitor_cannot_post(self):
        user = make_user(nickname="舊暱稱")

        response = self.client.post(self.url, {"nickname": "新暱稱"})

        self.assertRedirects(response, f"{reverse('accounts:login')}?next={self.url}")
        user.refresh_from_db()
        self.assertEqual(user.nickname, "舊暱稱")
