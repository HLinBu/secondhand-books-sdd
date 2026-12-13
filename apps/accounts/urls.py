from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = "accounts"

# 網址約定見 contracts/pages.md「帳號」
urlpatterns = [
    path("register/", views.register, name="register"),
    path("verify/<uidb64>/<token>/", views.verify_email, name="verify"),
    path("resend-verification/", views.resend_verification, name="resend_verification"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("profile/", views.profile, name="profile"),
    path("password/", views.PasswordChangeView.as_view(), name="password_change"),
    path("delete-request/", views.delete_request, name="delete_request"),
]
