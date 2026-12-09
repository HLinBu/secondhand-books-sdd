import datetime
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from apps.catalog.models import Listing
from apps.orders.models import Order, Shipment

from .factories import NOW, make_order

Status = Order.Status
THREE_DAYS = datetime.timedelta(days=3)
ONE_SECOND = datetime.timedelta(seconds=1)


def make_shipment(order, picked_up_at=None):
    """替訂單補上物流紀錄；有 picked_up_at 表示買家已取貨。"""
    return Shipment.objects.create(
        order=order,
        method=Shipment.Method.CONVENIENCE_STORE,
        tracking_number="TEST-0001",
        status=Shipment.Status.PICKED_UP if picked_up_at else Shipment.Status.SHIPPED,
        shipped_at=NOW - datetime.timedelta(days=1),
        picked_up_at=picked_up_at,
    )


def run(now=None):
    """執行期限處理指令，回傳它印出的摘要。"""
    out = StringIO()
    options = {"now": now.isoformat()} if now else {}
    call_command("process_order_deadlines", stdout=out, **options)
    return out.getvalue()


class ProcessOrderDeadlinesTests(TestCase):
    """OP-17：期限處理指令，用 --now 指定時間（FR-019、FR-020、research R-05）。"""

    def test_unshipped_order_is_cancelled_after_three_days(self):
        order = make_order(status=Status.AWAITING_SHIPMENT, created_at=NOW)
        run(now=NOW + THREE_DAYS)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.CANCELLED)
        self.assertEqual(order.cancel_reason, Order.CancelReason.NOT_SHIPPED_IN_TIME)
        self.assertEqual(order.cancelled_at, NOW + THREE_DAYS)
        self.assertEqual(order.listing.status, Listing.Status.ACTIVE)

    def test_unshipped_order_is_kept_before_three_days(self):
        order = make_order(status=Status.AWAITING_SHIPMENT, created_at=NOW)
        run(now=NOW + THREE_DAYS - ONE_SECOND)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.AWAITING_SHIPMENT)
        self.assertEqual(order.listing.status, Listing.Status.RESERVED)

    def test_picked_up_order_is_completed_after_three_days(self):
        order = make_order(status=Status.AWAITING_CONFIRMATION, created_at=NOW - datetime.timedelta(days=2))
        make_shipment(order, picked_up_at=NOW)
        run(now=NOW + THREE_DAYS)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.COMPLETED)
        self.assertEqual(order.completed_at, NOW + THREE_DAYS)
        self.assertEqual(order.listing.status, Listing.Status.SOLD)

    def test_picked_up_order_is_kept_before_three_days(self):
        """從取貨時間起算，不是下單時間（FR-020）。"""
        order = make_order(status=Status.AWAITING_CONFIRMATION, created_at=NOW - datetime.timedelta(days=30))
        make_shipment(order, picked_up_at=NOW)
        run(now=NOW + THREE_DAYS - ONE_SECOND)
        order.refresh_from_db()
        self.assertEqual(order.status, Status.AWAITING_CONFIRMATION)
        self.assertEqual(order.listing.status, Listing.Status.RESERVED)

    def test_disputed_order_is_never_touched(self):
        """AI-05：爭議處理中不自動確認，也不自動取消。"""
        order = make_order(status=Status.DISPUTED, created_at=NOW)
        make_shipment(order, picked_up_at=NOW)
        run(now=NOW + datetime.timedelta(days=30))
        order.refresh_from_db()
        self.assertEqual(order.status, Status.DISPUTED)
        self.assertEqual(order.listing.status, Listing.Status.RESERVED)

    def test_orders_in_other_states_are_not_touched(self):
        shipping = make_order(status=Status.SHIPPING, created_at=NOW)
        make_shipment(shipping)
        completed = make_order(status=Status.COMPLETED, created_at=NOW)
        cancelled = make_order(status=Status.CANCELLED, created_at=NOW)
        run(now=NOW + datetime.timedelta(days=30))
        untouched = [(shipping, Status.SHIPPING), (completed, Status.COMPLETED), (cancelled, Status.CANCELLED)]
        for order, status in untouched:
            with self.subTest(status=status):
                order.refresh_from_db()
                self.assertEqual(order.status, status)
        self.assertEqual(completed.completed_at, NOW)
        self.assertEqual(cancelled.cancelled_at, NOW)

    def test_prints_a_summary_with_counts(self):
        make_order(status=Status.AWAITING_SHIPMENT, created_at=NOW)
        make_order(status=Status.AWAITING_SHIPMENT, created_at=NOW)
        make_shipment(make_order(status=Status.AWAITING_CONFIRMATION), picked_up_at=NOW)
        output = run(now=NOW + THREE_DAYS)
        self.assertIn("取消 2 筆", output)
        self.assertIn("完成 1 筆", output)

    def test_running_twice_changes_nothing_more(self):
        order = make_order(status=Status.AWAITING_SHIPMENT, created_at=NOW)
        run(now=NOW + THREE_DAYS)
        output = run(now=NOW + datetime.timedelta(days=4))
        order.refresh_from_db()
        self.assertEqual(order.cancelled_at, NOW + THREE_DAYS)
        self.assertIn("取消 0 筆", output)

    def test_defaults_to_the_current_time(self):
        overdue = make_order(status=Status.AWAITING_SHIPMENT, created_at=timezone.now() - datetime.timedelta(days=4))
        fresh = make_order(status=Status.AWAITING_SHIPMENT, created_at=timezone.now())
        run()
        overdue.refresh_from_db()
        fresh.refresh_from_db()
        self.assertEqual(overdue.status, Status.CANCELLED)
        self.assertEqual(fresh.status, Status.AWAITING_SHIPMENT)

    def test_naive_now_uses_the_project_time_zone(self):
        """--now 沒寫時區時當成台北時間：NOW 是 20:00（+08:00）。"""
        order = make_order(status=Status.AWAITING_SHIPMENT, created_at=NOW)
        call_command("process_order_deadlines", now="2026-12-04T19:59:59", stdout=StringIO())
        order.refresh_from_db()
        self.assertEqual(order.status, Status.AWAITING_SHIPMENT)
        call_command("process_order_deadlines", now="2026-12-04T20:00:00", stdout=StringIO())
        order.refresh_from_db()
        self.assertEqual(order.status, Status.CANCELLED)

    def test_invalid_now_is_rejected(self):
        order = make_order(status=Status.AWAITING_SHIPMENT, created_at=NOW)
        with self.assertRaises(CommandError):
            call_command("process_order_deadlines", now="三天後", stdout=StringIO())
        order.refresh_from_db()
        self.assertEqual(order.status, Status.AWAITING_SHIPMENT)
