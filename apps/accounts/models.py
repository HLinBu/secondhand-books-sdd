from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.utils import timezone

from .managers import UserManager


class User(AbstractBaseUser, PermissionsMixin):
    """平台使用者（data-model：User）。

    - Email 作為登入帳號，不可重複
    - 角色：一般使用者或管理員（AI-10）；管理員可進入後台
    - 後台權限只由 role 推導，不另存欄位：is_staff 是 property，權限由
      accounts.backends.RolePermissionBackend 依 role 計算
    - is_active=False 表示停權（AI-06）
    - 密碼由 AbstractBaseUser 以雜湊保存（NFR-003）
    """

    class Role(models.TextChoices):
        MEMBER = "member", "一般使用者"
        ADMIN = "admin", "管理員"

    email = models.EmailField("Email", unique=True)
    nickname = models.CharField("暱稱", max_length=50)
    role = models.CharField("角色", max_length=10, choices=Role.choices, default=Role.MEMBER)
    email_verified = models.BooleanField("Email 已驗證", default=False)
    deletion_requested_at = models.DateTimeField("刪除帳號申請時間", null=True, blank=True)
    is_active = models.BooleanField(
        "啟用中", default=True, help_text="取消勾選即為停權，停權的使用者不能登入。"
    )
    date_joined = models.DateTimeField("註冊時間", default=timezone.now)

    # 不使用 Django 的 superuser：superuser 會跳過所有權限檢查，AdminLog 就無法保證唯讀。
    # 設成常數後，PermissionsMixin 的 is_superuser 欄位不會被繼承，資料庫也沒有這一欄。
    is_superuser = False

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = "使用者"
        verbose_name_plural = "使用者"

    def __str__(self):
        return f"{self.nickname}（{self.email}）"

    @property
    def is_admin_role(self):
        return self.role == self.Role.ADMIN

    @property
    def can_trade(self):
        """可否上架或下單（FR-002、AI-01）。

        這條規則只寫在這裡：頁面的 verified_required 和 service 的檢查都讀這個屬性，
        之後條件有變只要改一處（HW5 design review #10）。
        """
        return self.is_active and self.email_verified

    @property
    def is_staff(self):
        """可否進入後台。Django admin 只讀取這個屬性，所以不需要是資料庫欄位。"""
        return self.is_admin_role
