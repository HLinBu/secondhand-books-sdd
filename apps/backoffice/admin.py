"""管理後台的所有畫面（US7：OP-22 至 OP-27、FR-028 至 FR-030）。

使用者、書目、刊登、訂單、爭議、站內訊息、收藏與通知的後台畫面都註冊在這裡，不放在各 app 自己的 admin.py：
這些畫面要用 LoggedModelAdmin 和 backoffice.operations，而依賴方向是
backoffice → accounts、catalog、orders、messaging、favorites，反過來不行（HW5 design review #4；
accounts 的方向由 accounts/tests/test_dependencies.py 檢查）。

各畫面的原則：
- 只能由 service 建立或變更的資料（刊登、訂單、物流、評價、爭議），表單一律唯讀；
  管理員能做的變更是 OP-24 至 OP-27 的動作，動作只呼叫 backoffice.operations（HW5 design review #8）。
- 表單上開放的新增、修改、刪除，由 LoggedModelAdmin 寫入後台操作紀錄（FR-030）。
- 使用者欄位為空時顯示「已刪除的使用者」（Q-02）。
"""

from django.contrib import admin
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from unfold.admin import ModelAdmin
from unfold.decorators import display

from apps.accounts.models import User
from apps.catalog.models import Book, Listing
from apps.favorites.models import Favorite, Notification
from apps.messaging.models import Message
from apps.messaging.services import messages_for_listing
from apps.orders.models import Dispute, Order, Review, Shipment

from . import operations
from .admin_base import DELETED_USER_LABEL, LoggedModelAdmin, ServiceManagedAdmin, ViewOnlyAdmin, user_display
from .models import AdminLog


# django.contrib.auth 會自動註冊「群組」的後台畫面。這個專案的權限只由 role 決定（AI-10），
# 用不到群組；留著的話，在那個畫面做的操作也不會寫入後台操作紀錄（FR-030）。
admin.site.unregister(Group)


def image_gallery(urls, name, empty):
    """把一組圖片網址顯示成縮圖，點縮圖開原圖；沒有圖片時顯示 empty。name 用在替代文字。"""
    if not urls:
        return empty
    thumbnails = format_html_join(
        "",
        '<a href="{0}" target="_blank" rel="noopener">'
        '<img src="{0}" alt="{1} {2}" style="height: 160px; border-radius: 6px;"></a>',
        ((url, name, number) for number, url in enumerate(urls, start=1)),
    )
    return format_html('<div style="display: flex; flex-wrap: wrap; gap: 8px;">{}</div>', thumbnails)


# --- 使用者（T079：OP-26、OP-27） --------------------------------------------


@admin.register(User)
class UserAdmin(LoggedModelAdmin):
    """使用者。密碼欄位不放進表單，後台看不到也改不了密碼雜湊（NFR-003）。

    - 不能新增：一般使用者自行註冊，管理員用 createsuperuser 建立，或在這裡把角色改成管理員（AI-13）
    - 不能用內建的刪除：刪除帳號只有 operations.delete_account 一個入口（Q-02）
    - is_active 唯讀：停權只能用「停權」動作，才不會跳過「只能停權一般使用者」的規則
    """

    list_display = ["email", "nickname", "role", "email_verified", "suspension", "deletion_requested_at"]
    list_filter = ["role", "email_verified", "is_active", ("deletion_requested_at", admin.EmptyFieldListFilter)]
    search_fields = ["email", "nickname"]
    ordering = ["-date_joined"]
    fields = [
        "email",
        "nickname",
        "role",
        "email_verified",
        "is_active",
        "deletion_requested_at",
        "date_joined",
        "last_login",
    ]
    readonly_fields = ["email", "is_active", "deletion_requested_at", "date_joined", "last_login"]
    actions = ["suspend", "delete_account"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @display(description="停權狀態", ordering="is_active", label={"suspended": "danger", "active": "success"})
    def suspension(self, obj):
        return ("active", "正常") if obj.is_active else ("suspended", "已停權")

    @admin.action(description="停權", permissions=["operate"])
    def suspend(self, request, queryset):
        self.run_operation(request, queryset, operations.suspend_user, "已停權，這位使用者不能再登入。")

    @admin.action(description="執行刪除帳號申請", permissions=["operate"])
    def delete_account(self, request, queryset):
        self.run_operation(request, queryset, operations.delete_account, "帳號已刪除。")


# --- 書目與刊登（T081：OP-25） ------------------------------------------------


@admin.register(Book)
class BookAdmin(LoggedModelAdmin):
    """書目。書名、作者等資料可以在後台修改（例如更正錯字），修改與刪除都會留下紀錄。

    - 不能新增、ISBN 唯讀：書目由賣家上架時建立（OP-07），ISBN 的整理與檢查在 catalog.services
    - 還有刊登的書目不能刪除（Listing.book 是 PROTECT）
    """

    list_display = ["title", "author", "publisher", "isbn", "category"]
    list_filter = ["category"]
    search_fields = ["title", "author", "isbn"]
    readonly_fields = ["isbn"]

    def has_add_permission(self, request):
        return False


@admin.register(Listing)
class ListingAdmin(ServiceManagedAdmin):
    """刊登。內容與狀態都不能在表單修改（FR-010：「交易中」「已售出」的刊登不能修改），

    管理員能做的是「下架」（OP-25）。沒有訂單的刊登可以刪除；有訂單的刊登受 PROTECT 保護。
    """

    list_display = ["book", "seller_display", "price", "status", "created_at"]
    list_filter = ["status", "book__category"]
    search_fields = ["book__title", "book__isbn", "seller__email", "seller__nickname"]
    list_select_related = ["book", "seller"]
    fields = ["book", "seller_display", "price", "status", "condition_note", "created_at", "photos"]
    readonly_fields = fields
    actions = ["withdraw"]

    seller_display = user_display("seller", "賣家")

    @admin.display(description="刊登照片")
    def photos(self, obj):
        return image_gallery([photo.image.url for photo in obj.photos.all()], "刊登照片", "沒有照片")

    @admin.action(description="下架", permissions=["operate"])
    def withdraw(self, request, queryset):
        self.run_operation(request, queryset, operations.withdraw_listing, "已下架。")


# --- 訂單、物流、評價（T082） -------------------------------------------------


@admin.register(Order)
class OrderAdmin(ViewOnlyAdmin):
    """訂單。只能檢視：狀態只能由 orders.transitions.apply_event 變更（FR-021），

    買家、賣家、刊登、成交價是下單當下的快照，只由 place_order 寫入。

    收件人姓名、手機、地址是個資（NFR-007、HW5 design review #6）：清單、明細、搜尋都不使用
    recipient_* 欄位。管理員向 Order.recipient_info_for() 要資料會得到 None，所以這裡不顯示。
    """

    list_display = ["__str__", "listing", "buyer_display", "seller_display", "price", "status", "created_at"]
    list_filter = ["status", "cancel_reason"]
    search_fields = ["listing__book__title", "buyer__email", "seller__email"]
    list_select_related = ["listing__book", "buyer", "seller"]
    fields = [
        "listing",
        "buyer_display",
        "seller_display",
        "price",
        "status",
        "created_at",
        "completed_at",
        "cancelled_at",
        "cancel_reason",
    ]
    readonly_fields = fields

    buyer_display = user_display("buyer", "買家")
    seller_display = user_display("seller", "賣家")

    def lookup_allowed(self, lookup, value, request=None):
        # 網址參數（例如 ?recipient_name__startswith=王）也能篩選清單，等於可以一個字一個字試出收件資訊；
        # 收件欄位一律不能當篩選條件（NFR-007、HW5 design review #6）
        if lookup.split("__")[0].startswith("recipient_"):
            return False
        return super().lookup_allowed(lookup, value, request)


@admin.register(Shipment)
class ShipmentAdmin(ViewOnlyAdmin):
    """物流紀錄。由賣家出貨（OP-14）與買家取貨（OP-15）寫入，後台只能檢視。"""

    list_display = ["order", "method", "tracking_number", "status", "shipped_at", "picked_up_at"]
    list_filter = ["method", "status"]
    search_fields = ["tracking_number"]
    fields = list_display
    readonly_fields = fields


@admin.register(Review)
class ReviewAdmin(ViewOnlyAdmin):
    """交易評價。由買賣雙方在訂單完成後寫入（OP-21），後台只能檢視。"""

    list_display = ["order", "reviewer_display", "reviewee_display", "stars", "created_at"]
    list_filter = ["stars"]
    search_fields = ["content", "reviewer__email", "reviewee__email"]
    list_select_related = ["order", "reviewer", "reviewee"]
    fields = ["order", "reviewer_display", "reviewee_display", "stars", "content", "created_at"]
    readonly_fields = fields

    reviewer_display = user_display("reviewer", "評價者")
    reviewee_display = user_display("reviewee", "被評價者")


# --- 爭議（T083：OP-24） ------------------------------------------------------


@admin.register(Dispute)
class DisputeAdmin(ViewOnlyAdmin):
    """爭議案件。明細頁列出裁決需要的資料：刊登照片、爭議證據、該刊登的站內訊息（FR-025）。

    裁決結果、裁決者、裁決時間只由「裁決賣家有理」「裁決買家有理」兩個動作寫入。
    """

    list_display = ["__str__", "order_status", "ruling_display", "ruled_by_display", "created_at", "ruled_at"]
    list_filter = ["ruling"]
    search_fields = ["reason", "order__buyer__email", "order__seller__email"]
    list_select_related = ["order", "ruled_by"]
    ordering = ["ruling", "-created_at"]  # 尚未裁決的排在前面
    fieldsets = [
        ("爭議", {"fields": ["order", "order_status", "buyer", "seller", "reason", "created_at"]}),
        ("裁決前要看的資料", {"fields": ["listing_photos", "evidence_photos", "listing_messages"]}),
        ("裁決", {"fields": ["ruling_display", "ruled_by_display", "ruled_at"]}),
    ]
    readonly_fields = [field for _, options in fieldsets for field in options["fields"]]
    actions = ["rule_for_seller", "rule_for_buyer"]

    @admin.display(description="訂單狀態", ordering="order__status")
    def order_status(self, obj):
        return obj.order.get_status_display()

    @admin.display(description="買家")
    def buyer(self, obj):
        return str(obj.order.buyer or DELETED_USER_LABEL)

    @admin.display(description="賣家")
    def seller(self, obj):
        return str(obj.order.seller or DELETED_USER_LABEL)

    @admin.display(description="裁決結果", ordering="ruling")
    def ruling_display(self, obj):
        return obj.get_ruling_display() or "尚未裁決"

    @admin.display(description="裁決者", ordering="ruled_by")
    def ruled_by_display(self, obj):
        # ruled_by 是空的有兩種情況：還沒裁決，或裁決的管理員帳號已經刪除（Q-02）
        if not obj.ruling:
            return "尚未裁決"
        return str(obj.ruled_by or DELETED_USER_LABEL)

    @admin.display(description="刊登照片")
    def listing_photos(self, obj):
        return image_gallery([photo.image.url for photo in obj.order.listing.photos.all()], "刊登照片", "沒有照片")

    @admin.display(description="爭議證據")
    def evidence_photos(self, obj):
        # 證據照片可能含個資，經過權限檢查的網址提供（orders.views.dispute_evidence）
        urls = [reverse("orders:dispute_evidence", args=[evidence.pk]) for evidence in obj.evidence.all()]
        return image_gallery(urls, "爭議證據", "沒有證據照片")

    @admin.display(description="該刊登的站內訊息")
    def listing_messages(self, obj):
        # 這筆刊登的所有訊息，不只是這張訂單的買賣雙方：裁決時可能需要看賣家對其他人的說法
        rows = [
            (
                timezone.localtime(message.created_at).strftime("%Y/%m/%d %H:%M"),
                str(message.sender or DELETED_USER_LABEL),
                str(message.recipient or DELETED_USER_LABEL),
                message.content,
            )
            for message in messages_for_listing(obj.order.listing)
        ]
        if not rows:
            return "無訊息"
        items = format_html_join(
            "",
            '<li style="margin-bottom: 8px;"><div style="opacity: .7;">{} {} → {}</div>'
            '<div style="white-space: pre-wrap;">{}</div></li>',
            rows,
        )
        return format_html('<ol style="list-style: none; padding: 0; margin: 0;">{}</ol>', items)

    @admin.action(description="裁決賣家有理", permissions=["operate"])
    def rule_for_seller(self, request, queryset):
        self._rule(request, queryset, Dispute.Ruling.SELLER)

    @admin.action(description="裁決買家有理", permissions=["operate"])
    def rule_for_buyer(self, request, queryset):
        self._rule(request, queryset, Dispute.Ruling.BUYER)

    def _rule(self, request, queryset, ruling):
        def rule(dispute, actor):
            operations.rule_dispute(dispute, actor, ruling, timezone.now())

        self.run_operation(request, queryset, rule, f"已裁決{Dispute.Ruling(ruling).label}。")


# --- 站內訊息、收藏、站內通知（T080） ------------------------------------------


@admin.register(Message)
class MessageAdmin(ViewOnlyAdmin):
    """站內訊息。只由 messaging.services.send_message 建立（OP-28），後台只能檢視，
    用在裁決爭議與處理檢舉；寄件者或收件者的帳號刪除後顯示「已刪除的使用者」（Q-02）。
    """

    list_display = ["listing", "sender_display", "recipient_display", "short_content", "created_at"]
    search_fields = ["listing__book__title", "sender__email", "recipient__email"]
    list_select_related = ["listing__book", "sender", "recipient"]
    fields = ["listing", "sender_display", "recipient_display", "content", "created_at"]
    readonly_fields = fields

    sender_display = user_display("sender", "寄件者")
    recipient_display = user_display("recipient", "收件者")

    @admin.display(description="內容")
    def short_content(self, obj):
        return obj.content if len(obj.content) <= 30 else f"{obj.content[:30]}…"


@admin.register(Favorite)
class FavoriteAdmin(ViewOnlyAdmin):
    """收藏書目。由使用者自己建立與取消（OP-29），隨帳號刪除（Q-02），後台只能檢視。"""

    list_display = ["user", "book", "notify", "created_at"]
    list_filter = ["notify"]
    search_fields = ["user__email", "book__title", "book__isbn"]
    list_select_related = ["user", "book"]
    fields = list_display
    readonly_fields = fields


@admin.register(Notification)
class NotificationAdmin(ViewOnlyAdmin):
    """站內通知。新刊登上架時由系統建立（OP-30），隨帳號刪除（Q-02），後台只能檢視。"""

    list_display = ["recipient", "content", "is_read", "created_at"]
    list_filter = ["is_read"]
    search_fields = ["recipient__email", "content"]
    list_select_related = ["recipient"]
    fields = ["recipient", "listing", "content", "is_read", "created_at"]
    readonly_fields = fields


# --- 後台操作紀錄（T084） -----------------------------------------------------


@admin.register(AdminLog)
class AdminLogAdmin(ModelAdmin):
    """後台操作紀錄：只能看（P-05、FR-030）。

    權限系統已經只給管理員 view 權限（settings.ADMIN_ROLE_VIEW_ONLY_MODELS），
    這裡再關一次，之後權限設定有變動時，後台仍然不會出現新增、修改、刪除。
    """

    list_display = ["created_at", "actor_display", "target_label", "content"]
    list_filter = ["created_at", ("target_type", admin.RelatedOnlyFieldListFilter)]
    search_fields = ["actor_label", "target_label", "content"]
    list_select_related = ["actor"]
    fields = ["created_at", "actor_display", "target_label", "content"]
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="操作者", ordering="actor_label")
    def actor_display(self, obj):
        # 操作者的帳號已刪除時，用當時留下的 Email 讓紀錄仍然看得出是誰（HW5 design review #2）
        if obj.actor is None:
            return f"{DELETED_USER_LABEL}（{obj.actor_label}）"
        return str(obj.actor)
