from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import redirect


def verified_required(view_func):
    """需要登入且可以交易（AI-01：未驗證 Email 的帳號不能上架或下單）。

    「可以交易」的條件由 User.can_trade 決定，這裡不自己判斷欄位。
    """

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not user.can_trade:
            messages.error(request, "請先完成 Email 驗證，才能上架或下單。")
            return redirect(settings.LOGIN_REDIRECT_URL)
        return view_func(request, *args, **kwargs)

    return wrapper
