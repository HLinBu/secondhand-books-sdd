from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.backends.signed_cookies import SessionStore
from django.http import HttpResponse
from django.test import RequestFactory, TestCase

from apps.accounts.decorators import verified_required

from .factories import make_user


class CanTradeTests(TestCase):
    """AI-01：「誰可以上架或下單」只寫在 User.can_trade（HW5 design review #10）。"""

    def test_can_trade_requires_verified_active_account(self):
        user = make_user(email_verified=True)
        self.assertTrue(user.can_trade)

        user.email_verified = False
        self.assertFalse(user.can_trade)

        user.email_verified = True
        user.is_active = False
        self.assertFalse(user.can_trade)


class VerifiedRequiredUsesCanTradeTests(TestCase):
    """decorator 不自己判斷欄位，和 service 共用 can_trade。"""

    def call(self, user):
        request = RequestFactory().get("/listings/new/")
        request.user = user
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        return verified_required(lambda request: HttpResponse("ok"))(request)

    def test_user_who_can_trade_reaches_the_view(self):
        self.assertEqual(self.call(make_user()).status_code, 200)

    def test_unverified_user_is_turned_away(self):
        response = self.call(make_user(email_verified=False))
        self.assertEqual(response.status_code, 302)

    def test_decorator_follows_can_trade_not_its_own_rule(self):
        user = make_user(email_verified=True)
        user.is_active = False  # 已驗證但不能交易：decorator 只看 email_verified 的話會放行
        self.assertFalse(user.can_trade)
        self.assertEqual(self.call(user).status_code, 302)
