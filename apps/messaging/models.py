from django.conf import settings
from django.db import models
from django.utils import timezone

# 訊息內容的字數上限（AI 推測：規格書未定義，避免單則訊息過長）
MAX_CONTENT_LENGTH = 1000


class Message(models.Model):
    """站內訊息（data-model：Message，建議模組）。一則訊息一定屬於某筆刊登（FR-031）。

    只能由 messaging.services.send_message 建立，誰可以傳給誰的規則都在那裡。
    """

    listing = models.ForeignKey(
        "catalog.Listing", verbose_name="刊登", on_delete=models.CASCADE, related_name="messages"
    )
    # 帳號刪除後設為空，畫面顯示「已刪除的使用者」，訊息本身保留（Q-02、T080）
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="寄件者",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="messages_sent",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="收件者",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="messages_received",
    )
    content = models.TextField("內容", max_length=MAX_CONTENT_LENGTH)
    created_at = models.DateTimeField("時間", default=timezone.now)

    class Meta:
        verbose_name = "站內訊息"
        verbose_name_plural = "站內訊息"
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"訊息 #{self.pk}（刊登 #{self.listing_id}）"
