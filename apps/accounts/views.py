from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .forms import EmailAuthenticationForm, ProfileForm, RegistrationForm
from .tokens import email_verification_token

User = get_user_model()

SECONDS_PER_DAY = 24 * 60 * 60


def send_verification_email(request, user):
    """寄出含驗證連結的信（OP-01、FR-002）。開發環境會存成本機檔案（settings.EMAIL_BACKEND）。"""
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token.make_token(user)
    verify_url = request.build_absolute_uri(reverse("accounts:verify", args=[uidb64, token]))
    body = render_to_string(
        "accounts/verification_email.txt",
        {
            "user": user,
            "verify_url": verify_url,
            "valid_days": settings.PASSWORD_RESET_TIMEOUT // SECONDS_PER_DAY,
        },
    )
    send_mail("【二手書交易平台】請驗證你的 Email", body, None, [user.email])


@require_http_methods(["GET", "POST"])
def register(request):
    """OP-01 註冊：建立未驗證的一般使用者帳號，並寄出 Email 驗證信（FR-001、FR-002）。"""
    if request.user.is_authenticated:
        return redirect(settings.LOGIN_REDIRECT_URL)

    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        # 信寄不出去時帳號也不建立，避免留下一個收不到驗證信的帳號
        with transaction.atomic():
            user = form.save()
            send_verification_email(request, user)
        messages.success(request, f"註冊成功！驗證信已寄到 {user.email}，請點信中的連結完成驗證。")
        return redirect("accounts:login")
    return render(request, "accounts/register.html", {"form": form})


@require_GET
def verify_email(request, uidb64, token):
    """OP-02 驗證 Email：連結有效時把帳號標記為已驗證（FR-002）。

    連結無效、過期或已經用過時不改變資料，只顯示原因（pages.md 共同規則）。
    """
    try:
        user = User.objects.get(pk=urlsafe_base64_decode(uidb64).decode())
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    verified = user is not None and email_verification_token.check_token(user, token)
    if verified:
        user.email_verified = True
        user.save(update_fields=["email_verified"])
    return render(request, "accounts/verify_result.html", {"verified": verified})


@login_required
@require_POST
def resend_verification(request):
    """重新寄送驗證信：驗證連結過期或信件遺失時，未驗證的使用者可以再要一封（FR-002）。

    規格沒有這個操作；少了它，連結過期的帳號就永遠不能交易，也不能用同一個 Email 重新註冊。
    """
    if request.user.email_verified:
        messages.info(request, "你的 Email 已經驗證過了。")
    else:
        send_verification_email(request, request.user)
        messages.success(request, f"驗證信已重新寄到 {request.user.email}。")
    return redirect("accounts:profile")


class LoginView(auth_views.LoginView):
    """OP-03 登入：Email 與密碼正確，且帳號未停權（FR-003、AI-06）。

    登出直接使用 Django 的 LogoutView（只接受 POST），見 urls.py。
    """

    template_name = "accounts/login.html"
    authentication_form = EmailAuthenticationForm
    redirect_authenticated_user = True


@login_required
@require_http_methods(["GET", "POST"])
def profile(request):
    """OP-04 查看與修改個人檔案（FR-003）；平均評價由範本的 average_rating tag 取得（FR-004）。"""
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "個人檔案已更新。")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form})


@login_required
@require_http_methods(["GET", "POST"])
def delete_request(request):
    """OP-05 申請刪除帳號：記錄申請時間，由管理員在後台執行刪除（FR-005、OP-27）。

    已經申請過時不覆寫原本的申請時間，只顯示原因。
    """
    user = request.user
    if request.method == "POST":
        if user.deletion_requested_at is not None:
            messages.info(request, "你已經申請過刪除帳號，請等候管理員處理。")
        else:
            user.deletion_requested_at = timezone.now()
            user.save(update_fields=["deletion_requested_at"])
            messages.success(request, "已收到刪除帳號申請，管理員會在後台處理。")
        return redirect("accounts:profile")
    return render(request, "accounts/delete_request.html")
