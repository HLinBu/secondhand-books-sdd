from typing import NamedTuple

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.catalog.models import Listing
from apps.catalog.uploads import random_image_name
from apps.catalog.validators import validate_image


def dispute_evidence_path(instance, filename):
    return random_image_name("disputes", filename)


class RecipientInfo(NamedTuple):
    """買家收件資訊（P-03、V-05）。"""

    name: str
    phone: str
    address_or_store: str


class OrderQuerySet(models.QuerySet):
    def in_progress(self):
        return self.filter(status__in=Order.IN_PROGRESS_STATUSES)

    def involving(self, user):
        return self.filter(models.Q(buyer=user) | models.Q(seller=user))


class Order(models.Model):
    """訂單（data-model：Order）。

    status 只能由 orders.transitions.apply_event 依轉換表變更（FR-021、NFR-001）。
    """

    class Status(models.TextChoices):
        AWAITING_SHIPMENT = "awaiting_shipment", "待出貨"
        SHIPPING = "shipping", "運送中"
        AWAITING_CONFIRMATION = "awaiting_confirmation", "待確認收貨"
        COMPLETED = "completed", "訂單完成"
        CANCELLED = "cancelled", "已取消"
        DISPUTED = "disputed", "爭議處理中"

    class CancelReason(models.TextChoices):
        NOT_SHIPPED_IN_TIME = "not_shipped_in_time", "下單後 3 天未出貨"
        BUYER_BEFORE_SHIPMENT = "buyer_before_shipment", "出貨前取消（買家）"
        SELLER_BEFORE_SHIPMENT = "seller_before_shipment", "出貨前取消（賣家）"
        DISPUTE_FOR_BUYER = "dispute_for_buyer", "爭議裁決買家有理"

    # 「進行中」的訂單：賣家看得到收件資訊（FR-022），也是不能刪除帳號的條件（AI-09）
    IN_PROGRESS_STATUSES = (
        Status.AWAITING_SHIPMENT,
        Status.SHIPPING,
        Status.AWAITING_CONFIRMATION,
        Status.DISPUTED,
    )

    # 買家、賣家刪除帳號後設為空，畫面顯示「已刪除的使用者」（Q-02）
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="買家",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders_as_buyer",
    )
    # 下單當下的賣家，和 price 一樣是快照；只由 place_order() 從刊登帶入
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="賣家",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders_as_seller",
    )
    listing = models.ForeignKey(Listing, verbose_name="刊登", on_delete=models.PROTECT, related_name="orders")
    price = models.PositiveIntegerField("成交價", validators=[MinValueValidator(1)])
    created_at = models.DateTimeField("下單時間", default=timezone.now)
    status = models.CharField("訂單狀態", max_length=30, choices=Status.choices, default=Status.AWAITING_SHIPMENT)
    # 收件資訊是個資，顯示前一律透過 recipient_info_for()，不要直接讀這三個欄位
    recipient_name = models.CharField("收件人姓名", max_length=50)
    recipient_phone = models.CharField("手機", max_length=20)
    recipient_address_or_store = models.CharField("收件地址或取貨門市", max_length=200)
    completed_at = models.DateTimeField("訂單完成時間", null=True, blank=True)
    cancelled_at = models.DateTimeField("取消時間", null=True, blank=True)
    cancel_reason = models.CharField("取消原因", max_length=30, choices=CancelReason.choices, blank=True)

    objects = OrderQuerySet.as_manager()

    class Meta:
        verbose_name = "訂單"
        verbose_name_plural = "訂單"
        ordering = ["-created_at"]

    def __str__(self):
        return f"訂單 #{self.pk}"

    @property
    def is_in_progress(self):
        return self.status in self.IN_PROGRESS_STATUSES

    def recipient_info_for(self, viewer):
        """viewer 可以看到的收件資訊；不能看時回傳 None（FR-022、NFR-007、OP-18）。

        - 買家本人：一律看得到自己填的資料
        - 賣家：只在訂單進行中看得到
        - 其他人（包含未登入、管理員）：看不到

        頁面、後台、匯出都要用這個方法，不要直接讀 recipient_* 欄位（HW5 design review #6）。
        """
        viewer_id = getattr(viewer, "pk", None)
        if viewer_id is None:
            return None
        if viewer_id == self.buyer_id or (viewer_id == self.seller_id and self.is_in_progress):
            return RecipientInfo(self.recipient_name, self.recipient_phone, self.recipient_address_or_store)
        return None


class Shipment(models.Model):
    """物流紀錄（data-model：Shipment）。物流為模擬，不串接真實物流（FR-017）。"""

    class Method(models.TextChoices):
        CONVENIENCE_STORE = "convenience_store", "超商取貨"
        HOME_DELIVERY = "home_delivery", "宅配"

    class Status(models.TextChoices):
        SHIPPED = "shipped", "已出貨"
        PICKED_UP = "picked_up", "已取貨"

    order = models.OneToOneField(Order, verbose_name="訂單", on_delete=models.CASCADE, related_name="shipment")
    method = models.CharField("物流方式", max_length=20, choices=Method.choices)
    tracking_number = models.CharField("託運單號", max_length=50)
    status = models.CharField("物流狀態", max_length=20, choices=Status.choices, default=Status.SHIPPED)
    shipped_at = models.DateTimeField("出貨時間")
    picked_up_at = models.DateTimeField("取貨時間", null=True, blank=True)

    class Meta:
        verbose_name = "物流紀錄"
        verbose_name_plural = "物流紀錄"

    def __str__(self):
        return f"訂單 #{self.order_id} 的物流紀錄"


class Review(models.Model):
    """交易評價（data-model：Review）。"""

    order = models.ForeignKey(Order, verbose_name="訂單", on_delete=models.CASCADE, related_name="reviews")
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="評價者",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reviews_given",
    )
    reviewee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="被評價者",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reviews_received",
    )
    stars = models.PositiveSmallIntegerField("星等", validators=[MinValueValidator(1), MaxValueValidator(5)])
    content = models.TextField("內容", blank=True)
    created_at = models.DateTimeField("建立時間", default=timezone.now)

    class Meta:
        verbose_name = "交易評價"
        verbose_name_plural = "交易評價"
        constraints = [
            # 同一評價者對同一訂單只能評價一次（AI-04）
            models.UniqueConstraint(fields=["order", "reviewer"], name="one_review_per_reviewer_per_order"),
        ]

    def __str__(self):
        return f"訂單 #{self.order_id} 的評價（{self.stars} 星）"


class Dispute(models.Model):
    """爭議案件（data-model：Dispute）。一筆訂單最多一筆爭議。"""

    class Ruling(models.TextChoices):
        SELLER = "seller", "賣家有理"
        BUYER = "buyer", "買家有理"

    order = models.OneToOneField(Order, verbose_name="訂單", on_delete=models.CASCADE, related_name="dispute")
    reason = models.TextField("原因")
    created_at = models.DateTimeField("提出時間", default=timezone.now)
    ruling = models.CharField("裁決結果", max_length=10, choices=Ruling.choices, blank=True)
    ruled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="裁決者",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="disputes_ruled",
    )
    ruled_at = models.DateTimeField("裁決時間", null=True, blank=True)

    class Meta:
        verbose_name = "爭議案件"
        verbose_name_plural = "爭議案件"

    def __str__(self):
        return f"訂單 #{self.order_id} 的爭議"


class DisputeEvidence(models.Model):
    """爭議證據照片：1 到 5 張，規則同刊登照片。"""

    dispute = models.ForeignKey(Dispute, verbose_name="爭議案件", on_delete=models.CASCADE, related_name="evidence")
    image = models.ImageField("圖片檔", upload_to=dispute_evidence_path, validators=[validate_image])

    class Meta:
        verbose_name = "爭議證據"
        verbose_name_plural = "爭議證據"

    def __str__(self):
        return f"爭議 #{self.dispute_id} 的證據"
