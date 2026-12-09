"""US4 的頁面：下單、我的訂單、訂單詳情、出貨、取貨、確認收貨（OP-13 至 OP-16、OP-18）。

商業規則已在 test_services.py 測過；這裡測頁面有沒有接對 service，以及誰可以做什麼。
"""

import datetime
from unittest import mock

from django.conf import settings
from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse

from apps.accounts.tests.factories import make_admin, make_user
from apps.catalog.models import Listing
from apps.catalog.tests.factories import make_listing
from apps.orders.models import Order, Shipment

from .factories import NOW, RECIPIENT, make_order

Status = Order.Status
LOGIN_URL = "/accounts/login/"

RECIPIENT_FORM = {
    "name": RECIPIENT.name,
    "phone": RECIPIENT.phone,
    "address_or_store": RECIPIENT.address_or_store,
}
SHIP_FORM = {"method": Shipment.Method.HOME_DELIVERY, "tracking_number": "TEST-0001"}


def order_url(name, order):
    return reverse(f"orders:{name}", args=[order.pk])


def make_shipment(order, picked_up_at=None):
    return Shipment.objects.create(
        order=order,
        method=Shipment.Method.CONVENIENCE_STORE,
        tracking_number="TEST-0001",
        status=Shipment.Status.PICKED_UP if picked_up_at else Shipment.Status.SHIPPED,
        shipped_at=NOW,
        picked_up_at=picked_up_at,
    )


class OrderPageTestCase(TestCase):
    """頁面用 timezone.now() 判斷出貨、爭議與評價期限。

    測試資料的時間以 factories.NOW 為準，所以把「現在」固定在 NOW 之後 1 小時，
    結果才不會隨著實際執行測試的日期改變。
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._now_patcher = mock.patch(
            "django.utils.timezone.now", return_value=NOW + datetime.timedelta(hours=1)
        )
        cls._now_patcher.start()

    @classmethod
    def tearDownClass(cls):
        cls._now_patcher.stop()
        super().tearDownClass()

    def assertLoginRequired(self, response):
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(LOGIN_URL), response.url)

    def assertStatus(self, order, status):
        order.refresh_from_db()
        self.assertEqual(order.status, status)


class OrderCreatePageTests(OrderPageTestCase):
    """OP-13：下單頁。"""

    def setUp(self):
        self.listing = make_listing(price=450)
        self.buyer = make_user()
        self.url = reverse("orders:order_create", args=[self.listing.pk])

    def test_anonymous_is_sent_to_login(self):
        self.assertLoginRequired(self.client.get(self.url))
        self.assertLoginRequired(self.client.post(self.url, RECIPIENT_FORM))
        self.assertFalse(Order.objects.exists())

    def test_unverified_user_cannot_order(self):
        """AI-01：未驗證 Email 不能下單。"""
        self.client.force_login(make_user(email_verified=False))
        response = self.client.post(self.url, RECIPIENT_FORM)
        # verified_required 導回首頁；首頁屬於 catalog，這裡不跟著轉址，只看訊息
        self.assertRedirects(response, settings.LOGIN_REDIRECT_URL, fetch_redirect_response=False)
        self.assertIn("請先完成 Email 驗證", " ".join(str(message) for message in get_messages(response.wsgi_request)))
        self.assertFalse(Order.objects.exists())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.ACTIVE)

    def test_get_shows_the_listing_and_the_form(self):
        self.client.force_login(self.buyer)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.listing.book.title)
        self.assertContains(response, "450")
        self.assertContains(response, 'name="phone"')

    def test_post_creates_order_and_reserves_listing(self):
        self.client.force_login(self.buyer)
        response = self.client.post(self.url, RECIPIENT_FORM)
        order = Order.objects.get()
        self.assertRedirects(response, order_url("order_detail", order))
        self.assertEqual(order.status, Status.AWAITING_SHIPMENT)
        self.assertEqual(order.buyer, self.buyer)
        self.assertEqual(order.seller, self.listing.seller)
        self.assertEqual(order.price, 450)
        self.assertEqual(order.recipient_info_for(self.buyer), RECIPIENT)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.RESERVED)

    def test_every_recipient_field_is_required(self):
        """V-05：收件資訊三欄皆必填。"""
        self.client.force_login(self.buyer)
        for field in RECIPIENT_FORM:
            with self.subTest(missing=field):
                response = self.client.post(self.url, {**RECIPIENT_FORM, field: " "})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors[field])
        self.assertFalse(Order.objects.exists())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.ACTIVE)

    def test_seller_cannot_open_the_order_page_of_own_listing(self):
        """AI-08、pages.md：下單頁的角色是「不是該刊登的賣家」。"""
        self.client.force_login(self.listing.seller)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, RECIPIENT_FORM).status_code, 403)
        self.assertFalse(Order.objects.exists())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.ACTIVE)

    def test_listing_that_is_already_reserved_shows_the_reason(self):
        """NFR-002：刊登已被另一筆訂單鎖定時，第二次下單被拒絕。"""
        first = make_order(listing=make_listing(status=Listing.Status.RESERVED))
        self.client.force_login(self.buyer)
        response = self.client.post(reverse("orders:order_create", args=[first.listing_id]), RECIPIENT_FORM)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "這筆刊登目前無法下單")
        self.assertEqual(Order.objects.filter(listing=first.listing).count(), 1)

    def test_unknown_listing_is_404(self):
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(reverse("orders:order_create", args=[999999])).status_code, 404)


class OrderListPageTests(OrderPageTestCase):
    """我的訂單：買家、賣家分頁。"""

    def setUp(self):
        self.user = make_user()
        self.bought = make_order(buyer=self.user, listing=make_listing(price=111))
        self.sold = make_order(seller=self.user)
        self.other = make_order()
        self.url = reverse("orders:order_list")

    def test_anonymous_is_sent_to_login(self):
        self.assertLoginRequired(self.client.get(self.url))

    def test_buyer_tab_lists_only_orders_i_bought(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(list(response.context["orders"]), [self.bought])
        self.assertContains(response, order_url("order_detail", self.bought))
        self.assertContains(response, self.bought.listing.book.title)
        self.assertContains(response, "待出貨")

    def test_seller_tab_lists_only_orders_i_sold(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url, {"role": "seller"})
        self.assertEqual(list(response.context["orders"]), [self.sold])
        self.assertContains(response, order_url("order_detail", self.sold))
        self.assertNotContains(response, order_url("order_detail", self.other))

    def test_empty_list_renders(self):
        self.client.force_login(make_user())
        for role in ["buyer", "seller"]:
            with self.subTest(role=role):
                response = self.client.get(self.url, {"role": role})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(len(response.context["orders"]), 0)

    def test_list_never_shows_recipient_info(self):
        """NFR-007：收件資訊只出現在訂單詳情。"""
        self.client.force_login(self.user)
        for role in ["buyer", "seller"]:
            with self.subTest(role=role):
                response = self.client.get(self.url, {"role": role})
                for value in RECIPIENT:
                    self.assertNotContains(response, value)

    def test_deleted_counterpart_is_shown_as_deleted_user(self):
        """Q-02：對方刪除帳號後，訂單還在，顯示「已刪除的使用者」。"""
        self.bought.seller.delete()
        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.url), "已刪除的使用者")


class OrderDetailPageTests(OrderPageTestCase):
    """訂單詳情與 OP-18：只有買家或賣家可以開啟；賣家只在訂單進行中看得到收件資訊。"""

    def test_anonymous_is_sent_to_login(self):
        order = make_order()
        self.assertLoginRequired(self.client.get(order_url("order_detail", order)))

    def test_only_buyer_and_seller_can_open(self):
        order = make_order()
        for user, expected in [(order.buyer, 200), (order.seller, 200), (make_user(), 403), (make_admin(), 403)]:
            with self.subTest(user=user):
                self.client.force_login(user)
                response = self.client.get(order_url("order_detail", order))
                self.assertEqual(response.status_code, expected)
                if expected == 403:
                    self.assertNotIn(RECIPIENT.phone, response.content.decode())

    def test_unknown_order_is_404(self):
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(reverse("orders:order_detail", args=[999999])).status_code, 404)

    def test_seller_sees_recipient_info_only_while_in_progress(self):
        """FR-022、NFR-007。"""
        cases = [
            (Status.AWAITING_SHIPMENT, True),
            (Status.SHIPPING, True),
            (Status.AWAITING_CONFIRMATION, True),
            (Status.DISPUTED, True),
            (Status.COMPLETED, False),
            (Status.CANCELLED, False),
        ]
        for status, visible in cases:
            with self.subTest(status=status):
                order = make_order(status=status)
                self.client.force_login(order.seller)
                response = self.client.get(order_url("order_detail", order))
                self.assertEqual(response.status_code, 200)
                for value in RECIPIENT:
                    if visible:
                        self.assertContains(response, value)
                    else:
                        self.assertNotContains(response, value)

    def test_buyer_always_sees_own_recipient_info(self):
        for status in Status.values:
            with self.subTest(status=status):
                order = make_order(status=status)
                self.client.force_login(order.buyer)
                self.assertContains(self.client.get(order_url("order_detail", order)), RECIPIENT.phone)

    def test_recipient_info_disappears_for_seller_once_the_order_is_cancelled(self):
        order = make_order(status=Status.AWAITING_SHIPMENT)
        self.client.force_login(order.seller)
        self.assertContains(self.client.get(order_url("order_detail", order)), RECIPIENT.phone)
        self.client.post(order_url("order_cancel", order))
        self.assertStatus(order, Status.CANCELLED)
        self.assertNotContains(self.client.get(order_url("order_detail", order)), RECIPIENT.phone)

    def test_shows_status_price_and_both_parties(self):
        order = make_order(status=Status.AWAITING_SHIPMENT, listing=make_listing(price=450))
        self.client.force_login(order.buyer)
        response = self.client.get(order_url("order_detail", order))
        self.assertContains(response, "待出貨")
        self.assertContains(response, "450")
        self.assertContains(response, order.listing.book.title)
        self.assertContains(response, order.seller.nickname)

    def test_shows_shipment_and_cancel_reason(self):
        shipping = make_order(status=Status.SHIPPING)
        make_shipment(shipping)
        self.client.force_login(shipping.buyer)
        response = self.client.get(order_url("order_detail", shipping))
        self.assertContains(response, "超商取貨")
        self.assertContains(response, "TEST-0001")

        cancelled = make_order(status=Status.CANCELLED, cancel_reason=Order.CancelReason.NOT_SHIPPED_IN_TIME)
        self.client.force_login(cancelled.buyer)
        self.assertContains(self.client.get(order_url("order_detail", cancelled)), "下單後 3 天未出貨")

    def test_actions_depend_on_role_and_status(self):
        """訂單詳情只顯示目前這個人可以執行的操作。"""
        cases = [
            (Status.AWAITING_SHIPMENT, "seller", {"order_ship", "order_cancel"}),
            (Status.AWAITING_SHIPMENT, "buyer", {"order_cancel"}),
            (Status.SHIPPING, "seller", set()),
            (Status.SHIPPING, "buyer", {"order_pickup"}),
            (Status.AWAITING_CONFIRMATION, "seller", set()),
            (Status.AWAITING_CONFIRMATION, "buyer", {"order_confirm", "order_dispute"}),
            (Status.DISPUTED, "buyer", set()),
            (Status.DISPUTED, "seller", set()),
            (Status.CANCELLED, "buyer", set()),
            (Status.CANCELLED, "seller", set()),
        ]
        all_actions = ["order_ship", "order_pickup", "order_confirm", "order_cancel", "order_dispute", "order_review"]
        for status, role, expected in cases:
            with self.subTest(status=status, role=role):
                order = make_order(status=status)
                if status not in (Status.AWAITING_SHIPMENT, Status.CANCELLED):
                    make_shipment(order)
                self.client.force_login(getattr(order, role))
                content = self.client.get(order_url("order_detail", order)).content.decode()
                shown = {name for name in all_actions if order_url(name, order) in content}
                self.assertEqual(shown, expected)

    def test_deleted_counterpart_does_not_break_the_page(self):
        """Q-02：買家或賣家刪除帳號後欄位為空。"""
        order = make_order(status=Status.COMPLETED)
        buyer = order.buyer
        order.seller.delete()
        self.client.force_login(buyer)
        response = self.client.get(order_url("order_detail", order))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "已刪除的使用者")


class ShipPageTests(OrderPageTestCase):
    """OP-14：標記出貨。"""

    def setUp(self):
        self.order = make_order(status=Status.AWAITING_SHIPMENT)
        self.url = order_url("order_ship", self.order)

    def test_seller_sees_the_form(self):
        self.client.force_login(self.order.seller)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="tracking_number"')

    def test_seller_ships_the_order(self):
        self.client.force_login(self.order.seller)
        response = self.client.post(self.url, SHIP_FORM)
        self.assertRedirects(response, order_url("order_detail", self.order))
        self.assertStatus(self.order, Status.SHIPPING)
        shipment = self.order.shipment
        self.assertEqual(shipment.method, Shipment.Method.HOME_DELIVERY)
        self.assertEqual(shipment.tracking_number, "TEST-0001")
        self.assertEqual(shipment.status, Shipment.Status.SHIPPED)
        self.assertIsNotNone(shipment.shipped_at)

    def test_missing_tracking_number_changes_nothing(self):
        self.client.force_login(self.order.seller)
        response = self.client.post(self.url, {**SHIP_FORM, "tracking_number": ""})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["tracking_number"])
        self.assertStatus(self.order, Status.AWAITING_SHIPMENT)
        self.assertFalse(Shipment.objects.exists())

    def test_buyer_cannot_ship(self):
        self.client.force_login(self.order.buyer)
        response = self.client.post(self.url, SHIP_FORM, follow=True)
        self.assertRedirects(response, order_url("order_detail", self.order))
        self.assertContains(response, "只有這筆訂單的賣家可以執行這個操作")
        self.assertStatus(self.order, Status.AWAITING_SHIPMENT)
        self.assertFalse(Shipment.objects.exists())

    def test_buyer_does_not_get_the_form(self):
        self.client.force_login(self.order.buyer)
        self.assertRedirects(self.client.get(self.url), order_url("order_detail", self.order))
        # 表單沒填好也一樣回訂單詳情，不會把出貨表單顯示給買家
        self.assertRedirects(self.client.post(self.url, {}), order_url("order_detail", self.order))
        self.assertStatus(self.order, Status.AWAITING_SHIPMENT)

    def test_outsider_and_anonymous_are_refused(self):
        self.assertLoginRequired(self.client.post(self.url, SHIP_FORM))
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, SHIP_FORM).status_code, 403)
        self.assertStatus(self.order, Status.AWAITING_SHIPMENT)

    def test_order_that_is_already_shipped_cannot_be_shipped_again(self):
        order = make_order(status=Status.SHIPPING)
        make_shipment(order)
        self.client.force_login(order.seller)
        self.assertRedirects(self.client.get(order_url("order_ship", order)), order_url("order_detail", order))
        response = self.client.post(order_url("order_ship", order), SHIP_FORM, follow=True)
        self.assertContains(response, "「運送中」的訂單不能執行「賣家出貨」")
        self.assertStatus(order, Status.SHIPPING)
        self.assertEqual(Shipment.objects.filter(order=order).count(), 1)


class PickupPageTests(OrderPageTestCase):
    """OP-15：標記已取貨。"""

    def setUp(self):
        self.order = make_order(status=Status.SHIPPING)
        make_shipment(self.order)
        self.url = order_url("order_pickup", self.order)

    def test_buyer_marks_picked_up(self):
        self.client.force_login(self.order.buyer)
        response = self.client.post(self.url)
        self.assertRedirects(response, order_url("order_detail", self.order))
        self.assertStatus(self.order, Status.AWAITING_CONFIRMATION)
        self.assertEqual(self.order.shipment.status, Shipment.Status.PICKED_UP)
        self.assertIsNotNone(self.order.shipment.picked_up_at)

    def test_get_is_not_allowed(self):
        self.client.force_login(self.order.buyer)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertStatus(self.order, Status.SHIPPING)

    def test_seller_cannot_mark_picked_up(self):
        self.client.force_login(self.order.seller)
        response = self.client.post(self.url, follow=True)
        self.assertContains(response, "只有這筆訂單的買家可以執行這個操作")
        self.assertStatus(self.order, Status.SHIPPING)

    def test_outsider_and_anonymous_are_refused(self):
        self.assertLoginRequired(self.client.post(self.url))
        self.client.force_login(make_user())
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.assertStatus(self.order, Status.SHIPPING)

    def test_order_that_is_not_shipped_yet_is_refused(self):
        order = make_order(status=Status.AWAITING_SHIPMENT)
        self.client.force_login(order.buyer)
        response = self.client.post(order_url("order_pickup", order), follow=True)
        self.assertContains(response, "「待出貨」的訂單不能執行「買家標記已取貨」")
        self.assertStatus(order, Status.AWAITING_SHIPMENT)


class ConfirmPageTests(OrderPageTestCase):
    """OP-16：確認收貨。"""

    def setUp(self):
        self.order = make_order(status=Status.AWAITING_CONFIRMATION)
        make_shipment(self.order, picked_up_at=NOW)
        self.url = order_url("order_confirm", self.order)

    def test_buyer_confirms_and_listing_is_sold(self):
        self.client.force_login(self.order.buyer)
        response = self.client.post(self.url)
        self.assertRedirects(response, order_url("order_detail", self.order))
        self.assertStatus(self.order, Status.COMPLETED)
        self.assertIsNotNone(self.order.completed_at)
        self.assertEqual(self.order.listing.status, Listing.Status.SOLD)

    def test_get_is_not_allowed(self):
        self.client.force_login(self.order.buyer)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertStatus(self.order, Status.AWAITING_CONFIRMATION)

    def test_seller_cannot_confirm(self):
        self.client.force_login(self.order.seller)
        response = self.client.post(self.url, follow=True)
        self.assertContains(response, "只有這筆訂單的買家可以執行這個操作")
        self.assertStatus(self.order, Status.AWAITING_CONFIRMATION)

    def test_outsider_is_refused(self):
        self.client.force_login(make_user())
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.assertStatus(self.order, Status.AWAITING_CONFIRMATION)

    def test_order_that_is_still_shipping_is_refused(self):
        order = make_order(status=Status.SHIPPING)
        make_shipment(order)
        self.client.force_login(order.buyer)
        response = self.client.post(order_url("order_confirm", order), follow=True)
        self.assertContains(response, "「運送中」的訂單不能執行「買家確認收貨」")
        self.assertStatus(order, Status.SHIPPING)
        self.assertEqual(order.listing.status, Listing.Status.RESERVED)


class FullFlowTests(OrderPageTestCase):
    """quickstart 情境 1 的步驟 1 至 6：從下單到訂單完成都只透過頁面。"""

    def test_order_ship_pickup_confirm(self):
        listing = make_listing()
        buyer = make_user()

        self.client.force_login(buyer)
        self.client.post(reverse("orders:order_create", args=[listing.pk]), RECIPIENT_FORM)
        order = Order.objects.get()

        self.client.force_login(listing.seller)
        self.client.post(order_url("order_ship", order), SHIP_FORM)
        self.assertStatus(order, Status.SHIPPING)

        self.client.force_login(buyer)
        self.client.post(order_url("order_pickup", order))
        self.client.post(order_url("order_confirm", order))
        self.assertStatus(order, Status.COMPLETED)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.SOLD)
