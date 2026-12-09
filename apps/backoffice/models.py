from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.db import models


class AdminLogQuerySet(models.QuerySet):
    """禁止批次修改與刪除，確保紀錄只能新增。"""

    def update(self, **kwargs):
        raise PermissionError("後台操作紀錄不能修改。")

    def delete(self):
        raise PermissionError("後台操作紀錄不能刪除。")

    def for_target(self, obj):
        """某個物件的所有操作紀錄，例如某筆訂單或某位使用者。"""
        return self.filter(target_type=ContentType.objects.get_for_model(obj), target_id=obj.pk)


class AdminLog(models.Model):
    """後台操作紀錄（data-model：P-05、FR-030）。紀錄只能新增，不能修改或刪除。

    操作者與對象之後可能被刪除（Q-02），所以各存一份建立當下的文字快照：
    actor 變成空值之後，actor_label 仍看得出是哪位管理員（HW5 design review #2）。
    """

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="操作者",
        null=True,
        on_delete=models.SET_NULL,
        related_name="admin_logs",
    )
    actor_label = models.CharField("操作者（當時的 Email）", max_length=254)
    created_at = models.DateTimeField("時間", auto_now_add=True)
    target_type = models.ForeignKey(
        ContentType, verbose_name="對象類型", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    target_id = models.PositiveBigIntegerField("對象編號", null=True)
    target_label = models.CharField("對象", max_length=200)
    content = models.TextField("內容")

    objects = AdminLogQuerySet.as_manager()

    class Meta:
        verbose_name = "後台操作紀錄"
        verbose_name_plural = "後台操作紀錄"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["target_type", "target_id"], name="adminlog_target_idx")]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.target_label}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise PermissionError("後台操作紀錄不能修改。")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("後台操作紀錄不能刪除。")
