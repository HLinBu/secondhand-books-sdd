from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, BaseUserCreationForm

from . import throttle

User = get_user_model()


class RegistrationForm(BaseUserCreationForm):
    """註冊表單（OP-01、FR-001）：Email、暱稱、密碼、確認密碼。

    BaseUserCreationForm 負責兩次密碼比對、套用 AUTH_PASSWORD_VALIDATORS，
    並在 save() 以雜湊保存密碼（NFR-003）。
    表單只開放 email 與 nickname，角色與驗證狀態一律是 model 的預設值
    （一般使用者、未驗證），訪客不能自己指定（AI-13）。
    """

    class Meta:
        model = User
        fields = ["email", "nickname"]
        widgets = {
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "nickname": forms.TextInput(attrs={"autocomplete": "nickname"}),
        }
        help_texts = {
            "email": "登入用的帳號，註冊後會寄驗證信到這個信箱。",
            "nickname": "顯示給其他買家與賣家看的名稱。",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].label = "密碼"
        self.fields["password2"].label = "確認密碼"
        self.fields["password2"].help_text = "請再輸入一次密碼。"

    def clean_email(self):
        """Email 一律以小寫保存（與 UserManager 相同），大小寫不同也視為同一個帳號。"""
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("這個 Email 已經註冊過了。", code="duplicate_email")
        return email


class EmailAuthenticationForm(AuthenticationForm):
    """登入表單（OP-03）：帳號欄位是 Email。

    驗證邏輯沿用 AuthenticationForm；停權（is_active=False）的帳號在
    ModelBackend 就會被擋下，和密碼錯誤顯示同一個訊息（AI-06）。
    """

    username = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"}),
    )

    # Django 內建的訊息說「兩者皆區分大小寫」，但這裡的 Email 不分大小寫，所以改寫
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Email 或密碼不正確，請再試一次。",
    }

    def clean_username(self):
        # 帳號以小寫保存，登入時輸入大寫也要找得到
        return self.cleaned_data["username"].lower()

    def clean(self):
        # 失敗太多次時說明原因，而不是顯示「Email 或密碼不正確」（throttle.py）
        username = self.cleaned_data.get("username")
        if username and throttle.is_locked(username, self.request):
            raise forms.ValidationError(throttle.LOCKED_MESSAGE, code="too_many_attempts")
        return super().clean()


class ProfileForm(forms.ModelForm):
    """個人檔案表單（OP-04、FR-003）：只能修改暱稱。"""

    class Meta:
        model = User
        fields = ["nickname"]
