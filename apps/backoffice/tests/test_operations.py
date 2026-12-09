from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth import authenticate, get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from apps.accounts.tests.factories import TEST_PASSWORD, make_admin, make_user
from apps.backoffice.models import AdminLog
from apps.backoffice.operations import delete_account, rule_dispute, suspend_user, withdraw_listing
from apps.catalog.models import Listing
from apps.catalog.tests.factories import make_listing
from apps.orders.models import Dispute, Order
from apps.orders.tests.factories import NOW, make_dispute, make_order, make_review

User = get_user_model()


class RuleDisputeTests(TestCase):
    """OP-24：裁決爭議。不經過 admin 畫面也能執行並留下紀錄（HW5 design review #8）。"""

    def test_rule_dispute_without_admin_ui_transitions_and_logs(self):
        dispute = make_dispute()
        admin = make_admin()
        rule_dispute(dispute, admin, Dispute.Ruling.BUYER, now=NOW)
        dispute.order.refresh_from_db()
        self.assertEqual(dispute.order.status, Order.Status.CANCELLED)
        self.assertEqual(dispute.order.cancel_reason, Order.CancelReason.DISPUTE_FOR_BUYER)
        self.assertEqual(dispute.order.listing.status, Listing.Status.ACTIVE)
        self.assertEqual(AdminLog.objects.filter(actor=admin).count(), 1)
        self.assertEqual(AdminLog.objects.for_target(dispute).count(), 1)

    def test_ruling_for_seller_completes_order_and_records_who_ruled(self):
        dispute = make_dispute()
        admin = make_admin()
        rule_dispute(dispute, admin, Dispute.Ruling.SELLER, now=NOW)
        dispute.refresh_from_db()
        self.assertEqual(dispute.ruling, Dispute.Ruling.SELLER)
        self.assertEqual(dispute.ruled_by, admin)
        self.assertEqual(dispute.ruled_at, NOW)
        self.assertEqual(dispute.order.status, Order.Status.COMPLETED)
        self.assertEqual(dispute.order.listing.status, Listing.Status.SOLD)

    def test_dispute_cannot_be_ruled_twice(self):
        dispute = make_dispute()
        admin = make_admin()
        rule_dispute(dispute, admin, Dispute.Ruling.SELLER, now=NOW)
        with self.assertRaises(ValidationError):
            rule_dispute(dispute, admin, Dispute.Ruling.BUYER, now=NOW)
        self.assertEqual(AdminLog.objects.count(), 1)

    def test_ruling_an_order_that_is_no_longer_disputed_is_a_validation_error(self):
        dispute = make_dispute(order=make_order(status=Order.Status.COMPLETED))
        with self.assertRaises(ValidationError):
            rule_dispute(dispute, make_admin(), Dispute.Ruling.BUYER, now=NOW)
        dispute.refresh_from_db()
        self.assertEqual(dispute.ruling, "")
        self.assertFalse(AdminLog.objects.exists())

    def test_member_cannot_rule(self):
        dispute = make_dispute()
        with self.assertRaises(PermissionDenied):
            rule_dispute(dispute, make_user(), Dispute.Ruling.BUYER, now=NOW)
        dispute.order.refresh_from_db()
        self.assertEqual(dispute.order.status, Order.Status.DISPUTED)
        self.assertFalse(AdminLog.objects.exists())


class WithdrawListingTests(TestCase):
    """OP-25：管理員下架刊登。"""

    def test_admin_withdraws_active_listing_and_logs(self):
        listing = make_listing()
        admin = make_admin()
        withdraw_listing(listing, admin)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.WITHDRAWN)
        self.assertEqual(AdminLog.objects.for_target(listing).count(), 1)

    def test_listing_that_is_not_active_is_refused_without_log(self):
        for status in [Listing.Status.RESERVED, Listing.Status.SOLD, Listing.Status.WITHDRAWN]:
            with self.subTest(status=status):
                with self.assertRaises(ValidationError):
                    withdraw_listing(make_listing(status=status), make_admin())
        self.assertFalse(AdminLog.objects.exists())


class SuspendUserTests(TestCase):
    """OP-26：停權使用者。"""

    def test_suspended_user_cannot_log_in(self):
        user = make_user(email="suspended@example.com", password=TEST_PASSWORD)
        self.assertIsNotNone(authenticate(email="suspended@example.com", password=TEST_PASSWORD))
        admin = make_admin()
        suspend_user(user, admin)
        self.assertFalse(User.objects.get(pk=user.pk).is_active)
        self.assertIsNone(authenticate(email="suspended@example.com", password=TEST_PASSWORD))
        self.assertEqual(AdminLog.objects.for_target(user).count(), 1)

    def test_only_members_can_be_suspended(self):
        other_admin = make_admin()
        with self.assertRaises(ValidationError):
            suspend_user(other_admin, make_admin())
        self.assertTrue(User.objects.get(pk=other_admin.pk).is_active)
        self.assertFalse(AdminLog.objects.exists())

    def test_member_cannot_suspend(self):
        user = make_user()
        with self.assertRaises(PermissionDenied):
            suspend_user(user, make_user())
        self.assertTrue(User.objects.get(pk=user.pk).is_active)


class DeleteAccountTests(TestCase):
    """OP-27、Q-02：執行刪除帳號申請，規則集中在一個入口（HW5 design review #2、#8）。"""

    def test_delete_account_refused_with_active_order(self):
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
                    with self.assertRaises(ValidationError):
                        delete_account(user, make_admin())
                    self.assertTrue(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(AdminLog.objects.exists())

    def test_delete_account_requires_a_deletion_request(self):
        user = make_user()
        with self.assertRaises(ValidationError):
            delete_account(user, make_admin())
        self.assertTrue(User.objects.filter(pk=user.pk).exists())

    def test_delete_account_keeps_records_and_withdraws_active_listings(self):
        user = make_user(deletion_requested_at=NOW)
        admin = make_admin()
        active = make_listing(seller=user)
        sold_order = make_order(status=Order.Status.COMPLETED, seller=user)
        bought_order = make_order(status=Order.Status.COMPLETED, buyer=user)
        review = make_review(reviewee=user, stars=5)
        user_pk = user.pk

        delete_account(user, admin)

        self.assertFalse(User.objects.filter(pk=user_pk).exists())
        active.refresh_from_db()
        self.assertEqual(active.status, Listing.Status.WITHDRAWN)
        self.assertIsNone(active.seller)
        sold_order.refresh_from_db()
        bought_order.refresh_from_db()
        review.refresh_from_db()
        self.assertIsNone(sold_order.seller)
        self.assertIsNone(sold_order.listing.seller)
        self.assertIsNone(bought_order.buyer)
        self.assertIsNone(review.reviewee)
        log = AdminLog.objects.get()
        self.assertEqual(log.actor, admin)
        self.assertEqual(log.target_id, user_pk)

    def test_delete_account_removes_builtin_admin_history_about_the_user(self):
        """NFR-008：Django 內建的後台紀錄存有「暱稱（Email）」，刪除帳號時一併清掉。"""
        user = make_user(email="leaving@example.com", deletion_requested_at=NOW)
        other = make_user()
        admin = make_admin()
        content_type = ContentType.objects.get_for_model(User)
        for target in [user, other]:
            LogEntry.objects.create(
                user=admin, content_type=content_type, object_id=str(target.pk),
                object_repr=str(target), action_flag=CHANGE, change_message="",
            )

        delete_account(user, admin)

        self.assertFalse(LogEntry.objects.filter(object_repr__contains="leaving@example.com").exists())
        self.assertEqual(LogEntry.objects.filter(object_id=str(other.pk)).count(), 1)
        self.assertNotIn("leaving@example.com", AdminLog.objects.get().target_label)

    def test_member_cannot_delete_accounts(self):
        user = make_user(deletion_requested_at=NOW)
        with self.assertRaises(PermissionDenied):
            delete_account(user, make_user())
        self.assertTrue(User.objects.filter(pk=user.pk).exists())
