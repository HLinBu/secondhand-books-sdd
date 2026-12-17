from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.tests.factories import make_admin, make_user
from apps.backoffice import operations
from apps.backoffice.models import AdminLog
from apps.backoffice.services import record_admin_action
from apps.catalog.models import Book, Listing
from apps.catalog.tests.factories import make_listing
from apps.favorites.models import Favorite, Notification
from apps.messaging.models import Message
from apps.messaging.tests.factories import make_message
from apps.orders.models import Dispute, Order, Review, Shipment
from apps.orders.tests.factories import NOW, RECIPIENT, make_dispute, make_order, make_review

User = get_user_model()

REGISTERED_MODELS = [User, Book, Listing, Order, Shipment, Review, Dispute, Message, Favorite, Notification, AdminLog]
DELETED_USER = "已刪除的使用者"


def admin_url(model, page, *args):
    return reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_{page}", args=args)


def make_one_of_each(admin):
    """每一種後台資料各建立一筆，回傳 {model: 物件}。"""
    review = make_review(reviewee=make_user(), stars=4)
    dispute = make_dispute()
    shipment = Shipment.objects.create(
        order=make_order(status=Order.Status.SHIPPING),
        method=Shipment.Method.HOME_DELIVERY,
        tracking_number="TEST-0001",
        shipped_at=NOW,
    )
    listing = make_listing()
    fan = make_user()
    return {
        Message: make_message(listing, fan, listing.seller, "測試訊息"),
        Favorite: Favorite.objects.create(user=fan, book=listing.book),
        Notification: Notification.objects.create(recipient=fan, listing=listing, content="測試通知"),
        User: make_user(),
        Book: listing.book,
        Listing: listing,
        Order: dispute.order,
        Shipment: shipment,
        Review: review,
        Dispute: dispute,
        AdminLog: record_admin_action(admin, listing, "下架刊登"),
    }


class AdminSiteAccessTests(TestCase):
    """OP-22：只有管理員可以進入後台（FR-029、NFR-004、AI-10）。"""

    def assert_sent_to_admin_login(self, response):
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_member_is_refused(self):
        self.client.force_login(make_user())
        self.assert_sent_to_admin_login(self.client.get("/admin/"))

    def test_visitor_is_refused(self):
        self.assert_sent_to_admin_login(self.client.get("/admin/"))

    def test_suspended_admin_is_refused(self):
        self.client.force_login(make_admin(is_active=False))
        self.assert_sent_to_admin_login(self.client.get("/admin/"))

    def test_member_cannot_open_any_changelist(self):
        self.client.force_login(make_user())
        for model in REGISTERED_MODELS:
            with self.subTest(model=model.__name__):
                self.assert_sent_to_admin_login(self.client.get(admin_url(model, "changelist")))

    def test_admin_gets_in(self):
        self.client.force_login(make_admin())
        self.assertEqual(self.client.get("/admin/").status_code, 200)


class AdminBrowsingTests(TestCase):
    """OP-23：管理員可以查看使用者、刊登、訂單、爭議的清單與明細（FR-028）。

    管理員不是 superuser，這裡同時確認 RolePermissionBackend 給的權限足夠使用每個頁面。
    """

    def setUp(self):
        self.admin = make_admin()
        self.client.force_login(self.admin)
        self.objects = make_one_of_each(self.admin)

    def test_admin_can_open_every_changelist(self):
        for model in REGISTERED_MODELS:
            with self.subTest(model=model.__name__):
                self.assertEqual(self.client.get(admin_url(model, "changelist")).status_code, 200)

    def test_admin_can_open_every_detail_page(self):
        for model, obj in self.objects.items():
            with self.subTest(model=model.__name__):
                self.assertEqual(self.client.get(admin_url(model, "change", obj.pk)).status_code, 200)

    def test_changelists_can_be_searched(self):
        for model in REGISTERED_MODELS:
            with self.subTest(model=model.__name__):
                response = self.client.get(admin_url(model, "changelist"), {"q": "測試"})
                self.assertEqual(response.status_code, 200)

    def test_user_list_shows_account_state(self):
        make_user(email="pending@example.com", nickname="申請刪除的人", deletion_requested_at=NOW)
        make_user(email="suspended@example.com", is_active=False)
        response = self.client.get(admin_url(User, "changelist"))
        for text in ["pending@example.com", "申請刪除的人", "一般使用者", "管理員", "已停權", "刪除帳號申請時間"]:
            with self.subTest(text=text):
                self.assertContains(response, text)

    def test_user_pages_never_show_the_password_hash(self):
        user = make_user(password="Test-pass-123")
        for page in [admin_url(User, "changelist"), admin_url(User, "change", user.pk)]:
            with self.subTest(page=page):
                response = self.client.get(page)
                self.assertNotContains(response, user.password)
                self.assertNotContains(response, 'name="password"')


class RecipientInfoIsHiddenTests(TestCase):
    """NFR-007、HW5 design review #6：收件資訊是個資，後台不顯示也不能編輯。"""

    def setUp(self):
        self.client.force_login(make_admin())
        self.order = make_order()

    def assert_no_recipient_info(self, response):
        self.assertEqual(response.status_code, 200)
        for value in RECIPIENT:
            self.assertNotContains(response, value)
        self.assertNotContains(response, "recipient_")

    def test_order_list_does_not_show_recipient_info(self):
        self.assert_no_recipient_info(self.client.get(admin_url(Order, "changelist")))

    def test_order_list_cannot_be_searched_by_recipient_info(self):
        response = self.client.get(admin_url(Order, "changelist"), {"q": RECIPIENT.phone})
        self.assertEqual(response.context["cl"].result_count, 0)

    def test_order_detail_does_not_show_recipient_info(self):
        self.assert_no_recipient_info(self.client.get(admin_url(Order, "change", self.order.pk)))

    def test_dispute_detail_does_not_show_recipient_info(self):
        dispute = make_dispute()
        self.assert_no_recipient_info(self.client.get(admin_url(Dispute, "change", dispute.pk)))


class RecipientLookupIsRefusedTests(TestCase):
    """收件欄位不能當成網址參數篩選，否則可以一個字一個字試出收件資訊（NFR-007）。"""

    def test_recipient_lookups_are_refused(self):
        self.client.force_login(make_admin())
        make_order()
        for lookup in ["recipient_name__startswith", "recipient_phone__regex", "recipient_address__contains"]:
            with self.subTest(lookup=lookup):
                response = self.client.get(admin_url(Order, "changelist"), {lookup: "王"})
                # 不允許的篩選條件：Django 拒絕這個請求（DisallowedModelAdminLookup → 400），不會列出結果
                self.assertEqual(response.status_code, 400)

    def test_normal_filters_still_work(self):
        self.client.force_login(make_admin())
        response = self.client.get(admin_url(Order, "changelist"), {"status__exact": Order.Status.SHIPPING})
        self.assertEqual(response.status_code, 200)


class DeletedUserDisplayTests(TestCase):
    """Q-02、T080：使用者欄位為空時，後台顯示「已刪除的使用者」。"""

    def setUp(self):
        self.admin = make_admin()
        self.client.force_login(self.admin)

    def assert_shows_deleted_user(self, obj):
        model = type(obj)
        for page in [admin_url(model, "changelist"), admin_url(model, "change", obj.pk)]:
            with self.subTest(page=page):
                self.assertContains(self.client.get(page), DELETED_USER)

    def test_listing_without_seller(self):
        self.assert_shows_deleted_user(make_listing(seller=None))

    def test_order_without_buyer(self):
        self.assert_shows_deleted_user(make_order(buyer=None))

    def test_order_without_seller(self):
        order = make_order()
        Order.objects.filter(pk=order.pk).update(seller=None)
        self.assert_shows_deleted_user(order)

    def test_review_without_reviewer(self):
        review = make_review(reviewee=make_user(), stars=5)
        Review.objects.filter(pk=review.pk).update(reviewer=None)
        self.assert_shows_deleted_user(review)

    def test_review_without_reviewee(self):
        review = make_review(reviewee=make_user(), stars=5)
        Review.objects.filter(pk=review.pk).update(reviewee=None)
        self.assert_shows_deleted_user(review)

    def test_message_without_sender(self):
        listing = make_listing()
        self.assert_shows_deleted_user(make_message(listing, None, listing.seller))

    def test_message_without_recipient(self):
        self.assert_shows_deleted_user(make_message(make_listing(seller=None), make_user(), None))

    def test_ruled_dispute_whose_admin_was_deleted(self):
        dispute = make_dispute(ruling=Dispute.Ruling.SELLER, ruled_by=None, ruled_at=NOW)
        self.assert_shows_deleted_user(dispute)

    def test_unruled_dispute_is_not_shown_as_deleted_user(self):
        dispute = make_dispute()
        for page in [admin_url(Dispute, "changelist"), admin_url(Dispute, "change", dispute.pk)]:
            with self.subTest(page=page):
                response = self.client.get(page)
                self.assertNotContains(response, DELETED_USER)
                self.assertContains(response, "尚未裁決")

    def test_admin_log_whose_actor_was_deleted_still_shows_who_it_was(self):
        former_admin = make_admin(email="former-admin@example.com")
        log = record_admin_action(former_admin, make_listing(), "下架刊登")
        former_admin.delete()
        for page in [admin_url(AdminLog, "changelist"), admin_url(AdminLog, "change", log.pk)]:
            with self.subTest(page=page):
                response = self.client.get(page)
                self.assertContains(response, DELETED_USER)
                self.assertContains(response, "former-admin@example.com")


class MessagesFavoritesNotificationsAreViewOnlyTests(TestCase):
    """T080：站內訊息、收藏、站內通知只由使用者與系統建立，後台只能看。"""

    def setUp(self):
        self.client.force_login(make_admin())
        objects = make_one_of_each(make_admin())
        self.objects = {model: objects[model] for model in [Message, Favorite, Notification]}

    def test_cannot_add_change_or_delete(self):
        for model, obj in self.objects.items():
            with self.subTest(model=model.__name__):
                self.assertEqual(self.client.get(admin_url(model, "add")).status_code, 403)
                self.assertEqual(self.client.post(admin_url(model, "change", obj.pk), {}).status_code, 403)
                self.assertEqual(self.client.post(admin_url(model, "delete", obj.pk), {"post": "yes"}).status_code, 403)
                self.assertTrue(model.objects.filter(pk=obj.pk).exists())


class AccountDeletionKeepsMessagesTests(TestCase):
    """Q-02、T080：刪除帳號後，訊息保留並顯示「已刪除的使用者」；收藏與站內通知一併刪除。"""

    def test_delete_account(self):
        listing = make_listing()
        leaving = make_user(deletion_requested_at=NOW)
        asked = make_message(listing, leaving, listing.seller, "請問還有嗎？")
        answered = make_message(listing, listing.seller, leaving, "還有")
        Favorite.objects.create(user=leaving, book=listing.book)
        Notification.objects.create(recipient=leaving, listing=listing, content="有新的刊登")

        operations.delete_account(leaving, make_admin())

        asked.refresh_from_db()
        answered.refresh_from_db()
        self.assertIsNone(asked.sender)
        self.assertIsNone(answered.recipient)
        self.assertEqual(asked.content, "請問還有嗎？")
        self.assertFalse(Favorite.objects.exists())
        self.assertFalse(Notification.objects.exists())


class AdminLogIsReadOnlyTests(TestCase):
    """T084、P-05：後台操作紀錄在後台只能看，不能新增、修改、刪除。"""

    def setUp(self):
        self.admin = make_admin(email="actor@example.com")
        self.client.force_login(self.admin)
        self.listing = make_listing()
        self.log = record_admin_action(self.admin, self.listing, "下架刊登")

    def test_list_shows_time_actor_target_and_content(self):
        response = self.client.get(admin_url(AdminLog, "changelist"))
        for text in ["actor@example.com", f"刊登 #{self.listing.pk}", "下架刊登", str(self.log.created_at.year)]:
            with self.subTest(text=text):
                self.assertContains(response, text)

    def test_list_can_be_searched_by_content(self):
        record_admin_action(self.admin, make_user(), "停權使用者")
        response = self.client.get(admin_url(AdminLog, "changelist"), {"q": "停權"})
        self.assertEqual(response.context["cl"].result_count, 1)

    def test_cannot_add(self):
        self.assertEqual(self.client.get(admin_url(AdminLog, "add")).status_code, 403)
        self.assertEqual(self.client.post(admin_url(AdminLog, "add"), {"content": "偽造"}).status_code, 403)
        self.assertEqual(AdminLog.objects.count(), 1)

    def test_cannot_change(self):
        response = self.client.post(admin_url(AdminLog, "change", self.log.pk), {"content": "竄改"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(AdminLog.objects.get().content, "下架刊登")

    def test_cannot_delete(self):
        response = self.client.post(admin_url(AdminLog, "delete", self.log.pk), {"post": "yes"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(AdminLog.objects.count(), 1)

    def test_no_bulk_delete_action(self):
        response = self.client.post(
            admin_url(AdminLog, "changelist"),
            {"action": "delete_selected", "_selected_action": [self.log.pk], "post": "yes"},
        )
        self.assertNotEqual(response.status_code, 500)
        self.assertEqual(AdminLog.objects.count(), 1)
