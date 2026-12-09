from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from .uploads import cover_path, listing_photo_path
from .validators import validate_image


class Book(models.Model):
    """書目資料（data-model：Book）。書目與刊登分開存放，同一書目可以有多筆刊登（FR-007）。"""

    class Category(models.TextChoices):
        TEXTBOOK = "textbook", "教科書"
        FICTION = "fiction", "文學小說"
        BUSINESS = "business", "商業理財"
        LANGUAGE = "language", "語言學習"
        COMPUTING = "computing", "電腦資訊"
        ART = "art", "藝術設計"
        CHILDREN = "children", "兒童讀物"
        OTHER = "other", "其他"

    isbn = models.CharField("ISBN", max_length=20, unique=True)
    title = models.CharField("書名", max_length=200)
    author = models.CharField("作者", max_length=200)
    publisher = models.CharField("出版社", max_length=200)
    edition = models.CharField("版次", max_length=50, blank=True)
    category = models.CharField("分類", max_length=20, choices=Category.choices)
    cover = models.ImageField("封面", upload_to=cover_path, blank=True, validators=[validate_image])

    class Meta:
        verbose_name = "書目"
        verbose_name_plural = "書目"

    def __str__(self):
        return self.title


class Listing(models.Model):
    """刊登（data-model：Listing）。一筆刊登代表一本實體書（FR-009）。

    status 只能由 catalog.services 的函式變更，其他 app 不直接寫入，
    也不需要認識狀態代碼（HW5 design review #3）。
    """

    class Status(models.TextChoices):
        ACTIVE = "active", "上架中"
        RESERVED = "reserved", "交易中"
        SOLD = "sold", "已售出"
        WITHDRAWN = "withdrawn", "已下架"

    # 賣家刪除帳號後設為空，畫面顯示「已刪除的使用者」（Q-02）
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="賣家",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="listings",
    )
    book = models.ForeignKey(Book, verbose_name="書目", on_delete=models.PROTECT, related_name="listings")
    condition_note = models.TextField("書況說明")
    price = models.PositiveIntegerField("價格", validators=[MinValueValidator(1)], help_text="新台幣整數，至少 1 元。")
    status = models.CharField("狀態", max_length=20, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField("建立時間", default=timezone.now)

    class Meta:
        verbose_name = "刊登"
        verbose_name_plural = "刊登"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.book.title}（{self.price} 元）"


class ListingPhoto(models.Model):
    """刊登照片：一筆刊登 1 到 5 張（FR-008、AI-11）。"""

    listing = models.ForeignKey(Listing, verbose_name="刊登", on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField("圖片檔", upload_to=listing_photo_path, validators=[validate_image])

    class Meta:
        verbose_name = "刊登照片"
        verbose_name_plural = "刊登照片"

    def __str__(self):
        return f"刊登 #{self.listing_id} 的照片"
