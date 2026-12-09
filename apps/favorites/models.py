from django.conf import settings
from django.db import models
from django.utils import timezone


class Favorite(models.Model):
    """收藏書目（data-model：Favorite、FR-032）。收藏對象是書目，不是刊登。"""

    # 刪除帳號時收藏一併刪除（Q-02）
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="使用者", on_delete=models.CASCADE, related_name="favorites"
    )
    book = models.ForeignKey("catalog.Book", verbose_name="書目", on_delete=models.CASCADE, related_name="favorites")
    notify = models.BooleanField("到貨通知", default=True, help_text="這本書有新刊登時，以站內通知告知。")
    created_at = models.DateTimeField("收藏時間", default=timezone.now)

    class Meta:
        verbose_name = "收藏"
        verbose_name_plural = "收藏"
        ordering = ["-created_at", "-pk"]
        constraints = [
            # 同一使用者對同一書目只能收藏一次（data-model 設計決定）
            models.UniqueConstraint(fields=["user", "book"], name="favorite_unique_user_book"),
        ]

    def __str__(self):
        return f"{self.user} 收藏《{self.book}》"


class Notification(models.Model):
    """站內通知（data-model：站內通知、P-08、AI-07）。內容在建立時存成文字快照。"""

    # 刪除帳號時通知一併刪除（Q-02）
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="收件使用者", on_delete=models.CASCADE, related_name="notifications"
    )
    listing = models.ForeignKey(
        "catalog.Listing", verbose_name="相關刊登", on_delete=models.CASCADE, related_name="notifications"
    )
    content = models.CharField("內容", max_length=300)
    created_at = models.DateTimeField("建立時間", default=timezone.now)
    is_read = models.BooleanField("已讀", default=False)

    class Meta:
        verbose_name = "站內通知"
        verbose_name_plural = "站內通知"
        ordering = ["-created_at", "-pk"]
        # 導覽列每一頁都會查未讀數
        indexes = [models.Index(fields=["recipient", "is_read"], name="notification_unread_idx")]

    def __str__(self):
        return self.content
