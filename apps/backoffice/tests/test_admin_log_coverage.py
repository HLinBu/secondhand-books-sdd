from unittest import mock

from django.apps import apps
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.accounts.tests.factories import make_admin, make_user
from apps.backoffice.admin_base import LoggedModelAdmin
from apps.backoffice.models import AdminLog
from apps.catalog.models import Book, Listing
from apps.catalog.tests.factories import make_book, make_listing
from apps.orders.models import Dispute, Order, Review, Shipment
from apps.orders.tests.factories import NOW, make_dispute, make_order, make_review

User = get_user_model()


def admin_url(model, page, *args):
    return reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_{page}", args=args)


def book_form(book, **changes):
    """書目修改表單送出的資料（ISBN 唯讀，不在表單裡）。"""
    data = {
        "title": book.title,
        "author": book.author,
        "publisher": book.publisher,
        "edition": book.edition,
        "category": book.category,
    }
    data.update(changes)
    return data


class AdminLogCoverageTestCase(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.client.force_login(self.admin)


class EveryAdminScreenIsLoggedTests(TestCase):
    """FR-030：後台每個可以操作資料的畫面都要經過 LoggedModelAdmin。

    之後新增 model 的後台畫面時，如果忘了繼承 LoggedModelAdmin，這個測試會失敗。
    AdminLog 自己是唯讀的（見 test_access.AdminLogIsReadOnlyTests），不需要再記錄。
    """

    def test_every_project_model_admin_inherits_logged_model_admin(self):
        project_apps = {config.label for config in apps.get_app_configs() if config.name.startswith("apps.")}
        checked = []
        for model, model_admin in admin.site._registry.items():
            if model._meta.app_label not in project_apps or model is AdminLog:
                continue
            checked.append(model)
            with self.subTest(model=model.__name__):
                self.assertIsInstance(model_admin, LoggedModelAdmin)
        for model in [User, Listing, Order, Dispute]:
            with self.subTest(registered=model.__name__):
                self.assertIn(model, checked)

    def test_no_admin_screen_from_outside_the_project_is_registered(self):
        """例如 django.contrib.auth 的「群組」：它的新增、修改、刪除不會寫入 AdminLog，

        而且這個專案的權限只由 role 決定（AI-10），用不到群組。
        """
        outside = [model.__name__ for model in admin.site._registry if not model.__module__.startswith("apps.")]
        self.assertEqual(outside, [])


class ChangeIsLoggedTests(AdminLogCoverageTestCase):
    """在後台表單修改資料時，除了 Django 內建紀錄，也寫入 AdminLog。"""

    def test_changing_a_user_through_the_admin_writes_admin_log(self):
        user = make_user(nickname="原本的暱稱")
        response = self.client.post(
            admin_url(User, "change", user.pk),
            {"nickname": "新的暱稱", "role": User.Role.MEMBER, "email_verified": "on"},
        )
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertEqual(user.nickname, "新的暱稱")
        log = AdminLog.objects.for_target(user).get()
        self.assertEqual(log.actor, self.admin)
        self.assertIn("修改", log.content)
        self.assertIn("暱稱", log.content)  # 寫出改了哪些欄位
        self.assertNotIn("新的暱稱", log.content)  # 但不複製欄位的值（個資）
        self.assertEqual(LogEntry.objects.count(), 1)

    def test_promoting_a_user_to_admin_is_logged(self):
        """AI-13：管理員由平台建立。在後台把角色改成管理員也要留下紀錄。"""
        user = make_user()
        self.client.post(
            admin_url(User, "change", user.pk),
            {"nickname": user.nickname, "role": User.Role.ADMIN, "email_verified": "on"},
        )
        user.refresh_from_db()
        self.assertTrue(user.is_admin_role)
        self.assertIn("角色", AdminLog.objects.for_target(user).get().content)

    def test_changing_a_book_through_the_admin_writes_admin_log(self):
        book = make_book()
        response = self.client.post(admin_url(Book, "change", book.pk), book_form(book, title="改過的書名"))
        self.assertEqual(response.status_code, 302)
        book.refresh_from_db()
        self.assertEqual(book.title, "改過的書名")
        log = AdminLog.objects.for_target(book).get()
        self.assertEqual(log.target_label, f"書目 #{book.pk}")
        self.assertIn("書名", log.content)

    def test_isbn_cannot_be_changed_through_the_form(self):
        """ISBN 的整理與檢查在 catalog.services（AI-02），後台表單不能繞過。"""
        book = make_book()
        self.client.post(admin_url(Book, "change", book.pk), book_form(book, isbn="978-0-00-000000-0"))
        self.assertEqual(Book.objects.get(pk=book.pk).isbn, book.isbn)

    def test_rejected_form_writes_nothing(self):
        book = make_book()
        response = self.client.post(admin_url(Book, "change", book.pk), book_form(book, title=""))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(AdminLog.objects.exists())
        self.assertFalse(LogEntry.objects.exists())


class AdditionIsLoggedTests(AdminLogCoverageTestCase):
    """目前沒有任何後台畫面開放新增（見 OperationsNotOfferedInTheAdminTests），

    所以直接呼叫 Django 在新增成功後會呼叫的 log_addition，確認之後開放新增時一樣會留下紀錄。
    """

    def test_log_addition_writes_admin_log_and_django_log_entry(self):
        book = make_book()
        request = RequestFactory().post(admin_url(Book, "changelist"))
        request.user = self.admin
        admin.site._registry[Book].log_addition(request, book, [{"added": {}}])
        log = AdminLog.objects.for_target(book).get()
        self.assertEqual(log.actor, self.admin)
        self.assertIn("新增", log.content)
        self.assertEqual(LogEntry.objects.count(), 1)


class DeletionIsLoggedTests(AdminLogCoverageTestCase):
    """在後台刪除資料時寫入 AdminLog；紀錄不因對象被刪除而消失。"""

    def test_deleting_a_listing_writes_admin_log(self):
        listing = make_listing()
        listing_pk = listing.pk
        response = self.client.post(admin_url(Listing, "delete", listing_pk), {"post": "yes"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Listing.objects.filter(pk=listing_pk).exists())
        log = AdminLog.objects.get()
        self.assertEqual(log.actor, self.admin)
        self.assertEqual(log.target_id, listing_pk)
        self.assertEqual(log.target_label, f"刊登 #{listing_pk}")
        self.assertIn("刪除", log.content)

    def test_bulk_deleting_listings_writes_one_admin_log_each(self):
        listings = [make_listing(), make_listing()]
        pks = [listing.pk for listing in listings]
        response = self.client.post(
            admin_url(Listing, "changelist"),
            {"action": "delete_selected", "_selected_action": pks, "post": "yes"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Listing.objects.filter(pk__in=pks).exists())
        self.assertCountEqual(AdminLog.objects.values_list("target_id", flat=True), pks)

    def test_failed_bulk_delete_leaves_no_admin_log(self):
        """紀錄不能修改，所以刪除失敗時不能留下「已刪除」的紀錄：兩者在同一個交易。"""
        listing = make_listing()
        data = {"action": "delete_selected", "_selected_action": [listing.pk], "post": "yes"}
        listing_admin = admin.site._registry[Listing]
        with mock.patch.object(listing_admin, "delete_queryset", side_effect=RuntimeError("模擬刪除失敗")):
            with self.assertRaises(RuntimeError):
                self.client.post(admin_url(Listing, "changelist"), data)
        self.assertTrue(Listing.objects.filter(pk=listing.pk).exists())
        self.assertFalse(AdminLog.objects.exists())
        self.assertFalse(LogEntry.objects.exists())

    def test_listing_with_an_order_cannot_be_deleted(self):
        """訂單保護它的刊登（PROTECT），交易紀錄不會因為刪除刊登而消失。"""
        order = make_order(status=Order.Status.COMPLETED)
        self.client.post(admin_url(Listing, "delete", order.listing.pk), {"post": "yes"})
        self.client.post(
            admin_url(Listing, "changelist"),
            {"action": "delete_selected", "_selected_action": [order.listing.pk], "post": "yes"},
        )
        self.assertTrue(Listing.objects.filter(pk=order.listing.pk).exists())
        self.assertFalse(AdminLog.objects.exists())

    def test_deleting_a_book_writes_admin_log(self):
        book = make_book()
        book_pk = book.pk
        self.client.post(admin_url(Book, "delete", book_pk), {"post": "yes"})
        self.assertFalse(Book.objects.filter(pk=book_pk).exists())
        self.assertEqual(AdminLog.objects.get().target_id, book_pk)


class OperationsNotOfferedInTheAdminTests(AdminLogCoverageTestCase):
    """這些資料只能由各自的 service 建立與變更，後台表單不提供新增、修改、刪除，

    所以也沒有需要記錄的操作。管理員能做的是 OP-24 至 OP-27 的動作（見 test_ruling、test_admin_actions）。
    """

    def assert_forbidden(self, url, data=None):
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, data or {"post": "yes"}).status_code, 403)

    def test_user_cannot_be_added_or_deleted(self):
        user = make_user()
        self.assert_forbidden(admin_url(User, "add"), {"email": "new@example.com", "nickname": "新使用者"})
        self.assert_forbidden(admin_url(User, "delete", user.pk))
        self.assertTrue(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(User.objects.filter(email="new@example.com").exists())

    def test_book_cannot_be_added(self):
        self.assert_forbidden(admin_url(Book, "add"), {"isbn": "9780000099999", "title": "後台新增的測試書"})
        self.assertFalse(Book.objects.exists())

    def test_listing_cannot_be_added_or_changed(self):
        listing = make_listing(price=300)
        self.assert_forbidden(admin_url(Listing, "add"))
        response = self.client.post(admin_url(Listing, "change", listing.pk), {"price": 1, "condition_note": "竄改"})
        self.assertEqual(response.status_code, 403)
        listing.refresh_from_db()
        self.assertEqual(listing.price, 300)

    def test_order_cannot_be_added_changed_or_deleted(self):
        order = make_order()
        self.assert_forbidden(admin_url(Order, "add"))
        self.assert_forbidden(admin_url(Order, "delete", order.pk))
        response = self.client.post(
            admin_url(Order, "change", order.pk), {"status": Order.Status.COMPLETED, "price": 1}
        )
        self.assertEqual(response.status_code, 403)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.AWAITING_SHIPMENT)
        self.assertEqual(order.price, 300)

    def test_dispute_cannot_be_added_changed_or_deleted(self):
        dispute = make_dispute()
        self.assert_forbidden(admin_url(Dispute, "add"))
        self.assert_forbidden(admin_url(Dispute, "delete", dispute.pk))
        response = self.client.post(admin_url(Dispute, "change", dispute.pk), {"reason": "竄改"})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Dispute.objects.filter(pk=dispute.pk, reason="書況與描述不符").exists())

    def test_shipment_and_review_cannot_be_added_changed_or_deleted(self):
        review = make_review(reviewee=make_user(), stars=3)
        shipment = Shipment.objects.create(
            order=make_order(status=Order.Status.SHIPPING),
            method=Shipment.Method.CONVENIENCE_STORE,
            tracking_number="TEST-0002",
            shipped_at=NOW,
        )
        for obj in [review, shipment]:
            model = type(obj)
            with self.subTest(model=model.__name__):
                self.assert_forbidden(admin_url(model, "add"))
                self.assert_forbidden(admin_url(model, "delete", obj.pk))
                self.assertEqual(self.client.post(admin_url(model, "change", obj.pk), {}).status_code, 403)
        self.assertEqual(Review.objects.get().stars, 3)

    def tearDown(self):
        # 被拒絕的操作不會留下紀錄
        self.assertFalse(AdminLog.objects.exists())
