from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.tests.factories import TEST_PASSWORD, make_admin, make_user
from apps.backoffice.models import AdminLog
from apps.catalog.models import Listing
from apps.catalog.tests.factories import make_listing
from apps.orders.models import Order
from apps.orders.tests.factories import NOW, make_order

User = get_user_model()

USER_CHANGELIST = reverse("admin:accounts_user_changelist")
LISTING_CHANGELIST = reverse("admin:catalog_listing_changelist")


def action_names(response):
    """清單頁「動作」選單裡的動作名稱。"""
    return [name for name, _ in response.context["action_form"].fields["action"].choices if name]


def messages_of(response, level_tag):
    """動作執行後，回到清單頁時顯示給管理員的訊息。"""
    return [str(message) for message in response.context["messages"] if message.level_tag == level_tag]


class AdminActionTestCase(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.client.force_login(self.admin)

    def run_action(self, changelist, action, *objects):
        """在清單頁勾選 objects 後執行動作，回傳動作完成後重新顯示的清單頁。"""
        data = {"action": action, "_selected_action": [obj.pk for obj in objects]}
        return self.client.post(changelist, data, follow=True)


class WithdrawListingActionTests(AdminActionTestCase):
    """OP-25：後台的「下架」動作。"""

    def test_changelist_offers_withdraw(self):
        self.assertIn("withdraw", action_names(self.client.get(LISTING_CHANGELIST)))

    def test_active_listing_is_withdrawn_and_logged(self):
        listing = make_listing()
        response = self.run_action(LISTING_CHANGELIST, "withdraw", listing)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(messages_of(response, "error"), [])
        self.assertEqual(len(messages_of(response, "success")), 1)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.WITHDRAWN)
        log = AdminLog.objects.for_target(listing).get()
        self.assertEqual(log.actor, self.admin)

    def test_listing_in_any_other_status_is_refused(self):
        for status in [Listing.Status.RESERVED, Listing.Status.SOLD, Listing.Status.WITHDRAWN]:
            with self.subTest(status=status):
                listing = make_listing(status=status)
                response = self.run_action(LISTING_CHANGELIST, "withdraw", listing)
                self.assertEqual(len(messages_of(response, "error")), 1)
                self.assertIn("上架中", messages_of(response, "error")[0])
                listing.refresh_from_db()
                self.assertEqual(listing.status, status)
        self.assertFalse(AdminLog.objects.exists())

    def test_refused_listing_does_not_block_the_others(self):
        active, sold = make_listing(), make_listing(status=Listing.Status.SOLD)
        response = self.run_action(LISTING_CHANGELIST, "withdraw", active, sold)
        self.assertEqual(len(messages_of(response, "error")), 1)
        self.assertEqual(len(messages_of(response, "success")), 1)
        active.refresh_from_db()
        self.assertEqual(active.status, Listing.Status.WITHDRAWN)
        self.assertEqual(AdminLog.objects.count(), 1)

    def test_member_cannot_withdraw_through_the_admin(self):
        listing = make_listing()
        self.client.force_login(make_user())
        response = self.run_action(LISTING_CHANGELIST, "withdraw", listing)
        self.assertIn("/admin/login/", response.redirect_chain[0][0])
        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.ACTIVE)

    def test_status_cannot_be_changed_through_the_form(self):
        """刊登狀態只能由 catalog.services 變更（HW5 design review #3）。"""
        listing = make_listing()
        url = reverse("admin:catalog_listing_change", args=[listing.pk])
        self.assertNotContains(self.client.get(url), 'name="status"')
        self.client.post(
            url,
            {
                "seller": listing.seller.pk,
                "book": listing.book.pk,
                "condition_note": listing.condition_note,
                "price": listing.price,
                "status": Listing.Status.SOLD,
            },
        )
        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.ACTIVE)


class SuspendUserActionTests(AdminActionTestCase):
    """OP-26：後台的「停權」動作。"""

    def test_suspended_user_cannot_log_in(self):
        user = make_user(email="member@example.com", password=TEST_PASSWORD)
        response = self.run_action(USER_CHANGELIST, "suspend", user)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(messages_of(response, "error"), [])
        self.assertFalse(User.objects.get(pk=user.pk).is_active)
        self.client.logout()
        self.assertFalse(self.client.login(email="member@example.com", password=TEST_PASSWORD))
        log = AdminLog.objects.for_target(user).get()
        self.assertEqual(log.actor, self.admin)

    def test_admin_cannot_be_suspended(self):
        other_admin = make_admin()
        response = self.run_action(USER_CHANGELIST, "suspend", other_admin)
        self.assertEqual(len(messages_of(response, "error")), 1)
        self.assertTrue(User.objects.get(pk=other_admin.pk).is_active)
        self.assertFalse(AdminLog.objects.exists())

    def test_already_suspended_user_is_refused(self):
        user = make_user(is_active=False)
        response = self.run_action(USER_CHANGELIST, "suspend", user)
        self.assertEqual(len(messages_of(response, "error")), 1)
        self.assertFalse(AdminLog.objects.exists())

    def test_suspension_cannot_be_set_through_the_form(self):
        """停權只能透過動作，表單不能改 is_active（否則會跳過「只能停權一般使用者」的規則）。"""
        other_admin = make_admin()
        url = reverse("admin:accounts_user_change", args=[other_admin.pk])
        self.assertNotContains(self.client.get(url), 'name="is_active"')
        self.client.post(url, {"nickname": other_admin.nickname, "role": User.Role.ADMIN, "email_verified": "on"})
        self.assertTrue(User.objects.get(pk=other_admin.pk).is_active)


class DeleteAccountActionTests(AdminActionTestCase):
    """OP-27：後台的「執行刪除帳號申請」動作（FR-005、AI-09）。"""

    def test_refused_while_user_has_an_order_in_progress(self):
        in_progress = [
            Order.Status.AWAITING_SHIPMENT,
            Order.Status.SHIPPING,
            Order.Status.AWAITING_CONFIRMATION,
            Order.Status.DISPUTED,
        ]
        for status in in_progress:
            for role in ["buyer", "seller"]:
                with self.subTest(status=status, role=role):
                    user = make_user(deletion_requested_at=NOW)
                    make_order(status=status, **{role: user})
                    response = self.run_action(USER_CHANGELIST, "delete_account", user)
                    errors = messages_of(response, "error")
                    self.assertEqual(len(errors), 1)
                    self.assertIn("進行中的訂單", errors[0])
                    self.assertTrue(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(AdminLog.objects.exists())

    def test_refused_without_a_deletion_request(self):
        user = make_user()
        response = self.run_action(USER_CHANGELIST, "delete_account", user)
        self.assertEqual(len(messages_of(response, "error")), 1)
        self.assertTrue(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(AdminLog.objects.exists())

    def test_account_without_orders_in_progress_is_deleted_and_logged(self):
        user = make_user(deletion_requested_at=NOW)
        listing = make_listing(seller=user)
        finished = make_order(status=Order.Status.COMPLETED, buyer=user)
        user_pk = user.pk

        response = self.run_action(USER_CHANGELIST, "delete_account", user)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(messages_of(response, "error"), [])
        self.assertEqual(len(messages_of(response, "success")), 1)
        self.assertFalse(User.objects.filter(pk=user_pk).exists())
        listing.refresh_from_db()
        finished.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.WITHDRAWN)
        self.assertIsNone(listing.seller)
        self.assertIsNone(finished.buyer)
        log = AdminLog.objects.get()
        self.assertEqual(log.actor, self.admin)
        self.assertEqual(log.target_id, user_pk)

    def test_refused_user_does_not_block_the_others(self):
        busy = make_user(deletion_requested_at=NOW)
        make_order(buyer=busy)
        free = make_user(deletion_requested_at=NOW)
        response = self.run_action(USER_CHANGELIST, "delete_account", busy, free)
        self.assertEqual(len(messages_of(response, "error")), 1)
        self.assertTrue(User.objects.filter(pk=busy.pk).exists())
        self.assertFalse(User.objects.filter(pk=free.pk).exists())


class BuiltInUserDeletionIsDisabledTests(AdminActionTestCase):
    """刪除帳號只有 delete_account 一個入口（Q-02、HW5 design review #2）：Django 內建的刪除要關掉。"""

    def setUp(self):
        super().setUp()
        self.user = make_user(deletion_requested_at=NOW)
        make_order(buyer=self.user)  # 有進行中的訂單：不管從哪個入口都不能刪除

    def test_bulk_delete_action_is_not_offered(self):
        self.assertCountEqual(action_names(self.client.get(USER_CHANGELIST)), ["suspend", "delete_account"])

    def test_bulk_delete_action_does_nothing(self):
        self.client.post(
            USER_CHANGELIST, {"action": "delete_selected", "_selected_action": [self.user.pk], "post": "yes"}
        )
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_delete_page_is_forbidden(self):
        url = reverse("admin:accounts_user_delete", args=[self.user.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
