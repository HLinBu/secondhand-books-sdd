"""quickstart.md「驗收情境」情境 1 至情境 6 的逐步驗收（T100 的紀錄）。

每個情境一個 TestCase，每個步驟（或幾個連續步驟）一個測試方法，docstring 寫出步驟編號與預期結果。
操作盡量透過頁面（網址與表單）：每個人各用一個 Client（A、B、C、管理員），登入也走登入頁。
quickstart 寫「執行…的自動測試」的步驟（情境 2 步驟 1、情境 3）直接呼叫 service 或管理指令，
但結果仍在這裡檢查。

步驟之間有前後關係時，test_stepN 會先依序執行 step1 … stepN-1，再執行並檢查第 N 步；
所以每個測試方法都可以單獨執行，失敗時也看得出是哪一步。

只使用假資料：Email 一律 @example.com，ISBN 是虛構的 97800009 開頭號碼，
上傳的照片寫到暫存資料夾，不寫進專案的 media/。
"""

import datetime
import io
import os
import re
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import resolve, reverse
from PIL import Image

from apps.accounts.tests.factories import TEST_PASSWORD
from apps.backoffice.models import AdminLog
from apps.catalog.models import Book, Listing
from apps.catalog.validators import MAX_IMAGE_BYTES
from apps.favorites.models import Notification
from apps.messaging.models import Message
from apps.orders import services as order_services
from apps.orders.models import Dispute, Order, Review, Shipment
from apps.orders.services import average_rating_for

User = get_user_model()
Status = Order.Status
THREE_DAYS = datetime.timedelta(days=3)

# 虛構的收件資訊，不是真實個人資料
RECIPIENT = {"name": "測試收件人甲", "phone": "0900000123", "address_or_store": "測試超商虛構門市"}

USER_CHANGELIST = reverse("admin:accounts_user_changelist")
DISPUTE_CHANGELIST = reverse("admin:orders_dispute_changelist")
ADMIN_LOG_CHANGELIST = reverse("admin:backoffice_adminlog_changelist")


# --- 測試資料 ---------------------------------------------------------------


def image_upload(name="photo.jpg", fmt="JPEG", size=(24, 32)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "teal").save(buffer, format=fmt)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=f"image/{fmt.lower()}")


def oversized_image_upload():
    """一張真的 PNG 圖片，但檔案超過 6 MB（雜訊無法壓縮，檔案大小約等於像素資料）。"""
    buffer = io.BytesIO()
    width = height = 1500  # 1500 × 1500 × 3 bytes ≈ 6.4 MB
    Image.frombytes("RGB", (width, height), os.urandom(width * height * 3)).save(buffer, format="PNG")
    data = buffer.getvalue()
    assert len(data) >= 6 * 1024 * 1024 > MAX_IMAGE_BYTES
    return SimpleUploadedFile("big-photo.png", data, content_type="image/png")


def renamed_text_upload():
    """把文字檔的副檔名改成 .jpg。"""
    return SimpleUploadedFile("notes.jpg", "這是一個文字檔，不是圖片。".encode(), content_type="image/jpeg")


def messages_of(response, level_tag=None):
    """頁面上顯示的提示訊息（Django messages）。"""
    return [str(m) for m in response.context["messages"] if level_tag is None or m.level_tag == level_tag]


# --- 共用的頁面操作 ---------------------------------------------------------


# 流程會多次註冊與登入；換成較快的雜湊演算法，只影響這個測試的執行時間
@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class QuickstartTestCase(TestCase):
    def setUp(self):
        # 上傳的照片與（萬一用到的）信件檔都寫到暫存資料夾
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        emails = tempfile.TemporaryDirectory()
        self.addCleanup(emails.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name, EMAIL_FILE_PATH=emails.name)
        settings.enable()
        self.addCleanup(settings.disable)
        self.isbn_counter = 0

    # 帳號 -------------------------------------------------------------------

    def register(self, client, email, nickname):
        """OP-01：在註冊頁註冊，回傳驗證信裡的連結（路徑）。"""
        response = client.post(
            reverse("accounts:register"),
            {"email": email, "nickname": nickname, "password1": TEST_PASSWORD, "password2": TEST_PASSWORD},
        )
        self.assertEqual(response.status_code, 302, response.content.decode()[:500])
        self.assertEqual(mail.outbox[-1].to, [email])
        return re.search(r"http://testserver(\S+)", mail.outbox[-1].body).group(1)

    def register_and_verify(self, client, email, nickname):
        """OP-01、OP-02：註冊後開啟驗證信裡的連結。"""
        link = self.register(client, email, nickname)
        self.assertContains(client.get(link), "驗證")
        user = User.objects.get(email=email)
        self.assertTrue(user.email_verified)
        return user

    def login(self, client, email):
        """OP-03：在登入頁登入。"""
        client.post(reverse("accounts:logout"))
        response = client.post(reverse("accounts:login"), {"username": email, "password": TEST_PASSWORD})
        self.assertEqual(response.status_code, 302, response.content.decode()[:500])
        self.assertEqual(int(client.session["_auth_user_id"]), User.objects.get(email=email).pk)

    def member(self, email, nickname, verified=True):
        """建立一位一般使用者並回傳已登入的 Client（帳號本身不是這個情境要驗收的步驟）。"""
        User.objects.create_user(email=email, nickname=nickname, password=TEST_PASSWORD, email_verified=verified)
        client = Client()
        self.login(client, email)
        return client

    def admin_client(self, email="admin.quickstart@example.com"):
        """「測試管理員」：用 createsuperuser 的同一個入口建立，從後台登入頁登入。"""
        User.objects.create_superuser(email=email, password=TEST_PASSWORD, nickname="測試管理員")
        client = Client()
        response = client.post(
            reverse("admin:login"), {"username": email, "password": TEST_PASSWORD, "next": reverse("admin:index")}
        )
        self.assertEqual(response.status_code, 302, response.content.decode()[:500])
        self.assertEqual(client.get(reverse("admin:index")).status_code, 200)
        return client

    def run_admin_action(self, client, changelist, action, *objects):
        """在後台清單頁勾選 objects 後執行動作，回傳動作完成後重新顯示的清單頁。"""
        data = {"action": action, "_selected_action": [obj.pk for obj in objects]}
        response = client.post(changelist, data, follow=True)
        self.assertEqual(response.status_code, 200)
        return response

    # 刊登與訂單 -------------------------------------------------------------

    def next_isbn(self):
        """虛構的 ISBN-13（97800009 開頭），不對應真實書籍。"""
        self.isbn_counter += 1
        return f"97800009{self.isbn_counter:05d}"

    def listing_form(self, isbn, title="測試用的資料結構講義", author="測試作者甲", category="textbook", price=350,
                     photos=None):
        return {
            "isbn": isbn,
            "title": title,
            "author": author,
            "publisher": "測試出版社",
            "edition": "初版",
            "category": category,
            "condition_note": "封面有摺痕，內頁無劃記",
            "price": price,
            "photos": photos if photos is not None else [image_upload()],
        }

    def create_listing(self, client, isbn=None, **fields):
        """OP-07：在上架頁建立刊登，回傳 Listing。"""
        response = client.post(reverse("catalog:listing_create"), self.listing_form(isbn or self.next_isbn(), **fields))
        self.assertEqual(response.status_code, 302, response.content.decode()[:800])
        return Listing.objects.get(pk=resolve(response.url).kwargs["pk"])

    def place_order(self, client, listing):
        """OP-13：在下單頁填寫收件資訊並下單，回傳 Order。"""
        url = reverse("orders:order_create", args=[listing.pk])
        self.assertEqual(client.get(url).status_code, 200)
        response = client.post(url, {**RECIPIENT, "expected_price": listing.price})
        self.assertEqual(response.status_code, 302, response.content.decode()[:800])
        return Order.objects.get(pk=resolve(response.url).kwargs["pk"])

    def order_post(self, client, name, order, data=None):
        """訂單詳情上的操作（出貨、取貨、確認、取消、爭議、評價），回傳轉址後的頁面。"""
        response = client.post(reverse(f"orders:{name}", args=[order.pk]), data or {}, follow=True)
        self.assertEqual(response.status_code, 200)
        return response

    def ship(self, client, order, method=Shipment.Method.CONVENIENCE_STORE):
        response = self.order_post(client, "order_ship", order, {"method": method, "tracking_number": "TEST-QS-0001"})
        self.assertEqual(messages_of(response, "error"), [])
        return response

    def detail(self, client, order):
        return client.get(reverse("orders:order_detail", args=[order.pk]))

    def assert_status(self, order, order_status, listing_status=None):
        order.refresh_from_db()
        self.assertEqual(order.status, order_status)
        if listing_status is not None:
            order.listing.refresh_from_db()
            self.assertEqual(order.listing.status, listing_status)

    def run_steps(self, last):
        """依序執行 step1 … step{last}。"""
        for number in range(1, last + 1):
            getattr(self, f"step{number}")()


# --- 情境 1：完整交易流程（SC-001） -----------------------------------------


class Scenario1FullTradeTests(QuickstartTestCase):
    """情境 1：B 註冊並上架，A 下單，出貨、取貨、確認收貨，雙方互評。"""

    def setUp(self):
        super().setUp()
        self.a, self.b = Client(), Client()

    def step1(self):
        self.seller = self.register_and_verify(self.b, "seller.b@example.com", "測試賣家B")
        self.login(self.b, "seller.b@example.com")
        profile = self.b.get(reverse("accounts:profile"))
        self.assertEqual(profile.status_code, 200)
        self.assertContains(profile, "seller.b@example.com")

    def step2(self):
        self.listing = self.create_listing(
            self.b, title="測試用的作業系統概論", photos=[image_upload("cover.jpg", "JPEG")]
        )
        self.assertEqual(self.listing.photos.count(), 1)
        self.assertEqual(self.listing.status, Listing.Status.ACTIVE)
        self.assertContains(self.a.get(reverse("catalog:home"), {"q": "作業系統"}), "測試用的作業系統概論")
        self.assertContains(self.a.get(reverse("catalog:listing_detail", args=[self.listing.pk])), "上架中")

    def step3(self):
        self.buyer = self.register_and_verify(self.a, "buyer.a@example.com", "測試買家A")
        self.login(self.a, "buyer.a@example.com")
        self.order = self.place_order(self.a, self.listing)
        self.assert_status(self.order, Status.AWAITING_SHIPMENT, Listing.Status.RESERVED)
        self.assertContains(self.detail(self.a, self.order), "待出貨")
        self.assertContains(self.a.get(reverse("catalog:listing_detail", args=[self.listing.pk])), "交易中")

    def step4(self):
        self.ship(self.b, self.order, Shipment.Method.CONVENIENCE_STORE)
        self.assert_status(self.order, Status.SHIPPING)
        self.assertEqual(self.order.shipment.method, Shipment.Method.CONVENIENCE_STORE)
        self.assertContains(self.detail(self.b, self.order), "運送中")

    def step5(self):
        self.order_post(self.a, "order_pickup", self.order)
        self.assert_status(self.order, Status.AWAITING_CONFIRMATION)
        self.assertContains(self.detail(self.a, self.order), "待確認收貨")

    def step6(self):
        self.order_post(self.a, "order_confirm", self.order)
        self.assert_status(self.order, Status.COMPLETED, Listing.Status.SOLD)
        self.assertContains(self.detail(self.a, self.order), "訂單完成")

    def step7(self):
        self.assertIsNone(average_rating_for(self.seller))
        self.assertIsNone(average_rating_for(self.buyer))
        self.order_post(self.a, "order_review", self.order, {"stars": 5, "content": "出貨很快"})
        self.order_post(self.b, "order_review", self.order, {"stars": 4, "content": "付款乾脆"})
        self.assertEqual(average_rating_for(self.seller), 5.0)
        self.assertEqual(average_rating_for(self.buyer), 4.0)

        again = self.order_post(self.a, "order_review", self.order, {"stars": 1, "content": "再評一次"})
        self.assertTrue(messages_of(again, "error"))
        self.assertEqual(Review.objects.filter(order=self.order).count(), 2)
        self.assertEqual(average_rating_for(self.seller), 5.0)

    def test_step1_seller_registers_verifies_and_logs_in(self):
        """步驟 1：B 註冊、開啟驗證信連結、登入 → B 可以登入（OP-01 至 OP-03）。"""
        self.run_steps(1)

    def test_step2_listing_with_one_jpeg_appears_in_search(self):
        """步驟 2：B 建立刊登，附 1 張 JPEG 照片 → 刊登出現在首頁搜尋結果，狀態上架中（OP-07、OP-10）。"""
        self.run_steps(2)

    def test_step3_buyer_orders(self):
        """步驟 3：A 下單並填寫收件資訊 → 訂單「待出貨」，刊登「交易中」（OP-13）。"""
        self.run_steps(3)

    def test_step4_seller_ships_by_convenience_store(self):
        """步驟 4：B 標記出貨，選超商取貨 → 訂單「運送中」（OP-14）。"""
        self.run_steps(4)

    def test_step5_buyer_picks_up(self):
        """步驟 5：A 標記已取貨 → 訂單「待確認收貨」（OP-15）。"""
        self.run_steps(5)

    def test_step6_buyer_confirms(self):
        """步驟 6：A 確認收貨 → 訂單「訂單完成」，刊登「已售出」（OP-16）。"""
        self.run_steps(6)

    def test_step7_both_review_and_second_review_is_refused(self):
        """步驟 7：A、B 互評 → 雙方平均評價更新；再評一次被拒絕（OP-21）。"""
        self.run_steps(7)


# --- 情境 2：不可重複售出（SC-003） -----------------------------------------


class Scenario2NoDoubleSaleTests(QuickstartTestCase):
    """情境 2：同一筆刊登只會成立一筆訂單；賣家不能對自己的刊登下單。"""

    def setUp(self):
        super().setUp()
        self.a = self.member("buyer.a@example.com", "測試買家A")
        self.b = self.member("seller.b@example.com", "測試賣家B")
        self.c = self.member("buyer.c@example.com", "測試買家C")
        self.listing = self.create_listing(self.b, title="測試用的線性代數")

    def test_step1_simultaneous_orders_only_one_succeeds(self):
        """步驟 1：同時下單 → 只有一筆訂單成立（OP-13、research R-03）。

        SQLite 的測試資料庫無法穩定地用多個執行緒重現同時下單，這裡用固定的交錯順序重現：
        A 的下單請求已經讀到刊登、表單也通過檢查（頁面上看到的是「上架中」），
        在交給 place_order 之前，C 的下單請求整個完成。A 接著執行 place_order 時，
        只能靠 reserve_listing 的條件更新擋下（條件更新本身另由
        catalog/tests/test_listing_status.py 的 test_reserve_listing_only_succeeds_once 測試）。

        C 的請求不能插在 place_order 的 transaction.atomic() 裡面：測試中兩個請求共用同一條
        資料庫連線，A 失敗時會連同 C 已成立的訂單一起 rollback，和真實的兩條連線不同。
        """
        url = reverse("orders:order_create", args=[self.listing.pk])
        form = {**RECIPIENT, "expected_price": self.listing.price}
        # 兩人都打開了下單頁，看到的刊登都是上架中
        self.assertEqual(self.a.get(url).status_code, 200)
        self.assertEqual(self.c.get(url).status_code, 200)

        real_place_order = order_services.place_order
        rival_responses = []
        interleaved = False

        def place_order_after_rival(*args, **kwargs):
            nonlocal interleaved
            if not interleaved:
                interleaved = True  # C 的下單也會經過這裡，只插隊一次
                rival_responses.append(self.c.post(url, form))
            return real_place_order(*args, **kwargs)

        with mock.patch("apps.orders.services.place_order", side_effect=place_order_after_rival):
            response = self.a.post(url, form)

        self.assertEqual(rival_responses[0].status_code, 302)  # C 成立
        self.assertEqual(response.status_code, 200)  # A 留在下單頁，顯示原因
        self.assertContains(response, "這筆刊登目前無法下單。")
        self.assertEqual(Order.objects.filter(listing=self.listing).count(), 1)
        order = Order.objects.get(listing=self.listing)
        self.assertEqual(order.buyer.email, "buyer.c@example.com")
        self.assert_status(order, Status.AWAITING_SHIPMENT, Listing.Status.RESERVED)

        # 之後再送出一次（例如重新整理）也一樣被拒絕
        self.assertContains(self.a.post(url, form), "這筆刊登目前無法下單。")
        self.assertEqual(Order.objects.filter(listing=self.listing).count(), 1)

    def test_step2_seller_cannot_order_own_listing(self):
        """步驟 2：B 對自己的刊登下單 → 被拒絕（OP-13、AI-08）。"""
        url = reverse("orders:order_create", args=[self.listing.pk])
        self.assertEqual(self.b.get(url).status_code, 403)
        response = self.b.post(url, {**RECIPIENT, "expected_price": self.listing.price})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Order.objects.exists())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.Status.ACTIVE)


# --- 情境 3：期限自動轉換（SC-004） -----------------------------------------


class Scenario3DeadlineTests(QuickstartTestCase):
    """情境 3：期限處理指令（OP-17）。訂單由頁面建立，再用 --now 指定 3 天後的時間執行指令。

    指令的細部規則（剛好 3 天、差 1 秒等）由 orders/tests/test_deadlines.py 測試。
    """

    def setUp(self):
        super().setUp()
        self.a = self.member("buyer.a@example.com", "測試買家A")
        self.b = self.member("seller.b@example.com", "測試賣家B")
        self.listing = self.create_listing(self.b, title="測試用的計算機組織")
        self.order = self.place_order(self.a, self.listing)

    def run_deadlines(self, now):
        out = io.StringIO()
        call_command("process_order_deadlines", now=now.isoformat(), stdout=out)
        return out.getvalue()

    def test_step1_unshipped_for_three_days_is_cancelled(self):
        """步驟 1：下單滿 3 天未出貨 → 訂單「已取消」，刊登回到「上架中」（OP-17）。"""
        output = self.run_deadlines(self.order.created_at + THREE_DAYS)
        self.assertIn("自動取消 1 筆", output)
        self.assert_status(self.order, Status.CANCELLED, Listing.Status.ACTIVE)
        self.assertEqual(self.order.cancel_reason, Order.CancelReason.NOT_SHIPPED_IN_TIME)
        self.assertContains(self.detail(self.a, self.order), "已取消")
        self.assertContains(self.a.get(reverse("catalog:home")), "測試用的計算機組織")

    def test_step2_picked_up_unconfirmed_for_three_days_is_completed(self):
        """步驟 2：取貨滿 3 天未確認 → 訂單「訂單完成」（OP-17）。"""
        self.ship(self.b, self.order)
        self.order_post(self.a, "order_pickup", self.order)
        self.assert_status(self.order, Status.AWAITING_CONFIRMATION)
        picked_up_at = Shipment.objects.get(order=self.order).picked_up_at

        output = self.run_deadlines(picked_up_at + THREE_DAYS)
        self.assertIn("自動完成 1 筆", output)
        self.assert_status(self.order, Status.COMPLETED, Listing.Status.SOLD)
        self.assertContains(self.detail(self.a, self.order), "訂單完成")

    def test_step3_disputed_order_is_left_alone(self):
        """步驟 3：爭議處理中滿 3 天 → 訂單維持「爭議處理中」（OP-17、AI-05）。"""
        self.ship(self.b, self.order)
        self.order_post(self.a, "order_pickup", self.order)
        self.order_post(self.a, "order_dispute", self.order, {"reason": "缺頁", "photos": [image_upload("ev.jpg")]})
        self.assert_status(self.order, Status.DISPUTED, Listing.Status.RESERVED)
        dispute = Dispute.objects.get(order=self.order)

        output = self.run_deadlines(dispute.created_at + THREE_DAYS + datetime.timedelta(days=1))
        self.assertIn("自動取消 0 筆", output)
        self.assertIn("自動完成 0 筆", output)
        self.assert_status(self.order, Status.DISPUTED, Listing.Status.RESERVED)


# --- 情境 4：取消與爭議（SC-002） -------------------------------------------


class Scenario4CancelAndDisputeTests(QuickstartTestCase):
    """情境 4：出貨前取消、出貨後不能取消、提出爭議、管理員看資料並裁決、已取消的訂單不能評價。"""

    def setUp(self):
        super().setUp()
        self.a = self.member("buyer.a@example.com", "測試買家A")
        self.b = self.member("seller.b@example.com", "測試賣家B")
        self.listing = self.create_listing(
            self.b, title="測試用的離散數學", photos=[image_upload("listing-photo.jpg")]
        )

    def step1(self):
        first = self.place_order(self.a, self.listing)
        self.assert_status(first, Status.AWAITING_SHIPMENT, Listing.Status.RESERVED)
        response = self.order_post(self.b, "order_cancel", first)
        self.assertEqual(messages_of(response, "error"), [])
        self.assert_status(first, Status.CANCELLED, Listing.Status.ACTIVE)
        self.assertEqual(first.cancel_reason, Order.CancelReason.SELLER_BEFORE_SHIPMENT)
        self.assertContains(self.a.get(reverse("catalog:home")), "測試用的離散數學")

    def step2(self):
        # 刊登回到上架中之後，A 重新下單，B 出貨
        self.order = self.place_order(self.a, self.listing)
        self.ship(self.b, self.order)
        self.assert_status(self.order, Status.SHIPPING)
        response = self.order_post(self.a, "order_cancel", self.order)
        self.assertTrue(messages_of(response, "error"))
        self.assert_status(self.order, Status.SHIPPING, Listing.Status.RESERVED)
        self.assertIsNone(self.order.cancelled_at)

    def step3(self):
        # 提出爭議之前，雙方在這筆刊登有站內訊息往來（步驟 4 要在後台看到）
        messages_url = reverse("messaging:listing_messages", args=[self.listing.pk])
        self.assertEqual(self.a.post(messages_url, {"content": "請問書有缺頁嗎？"}).status_code, 302)
        buyer = User.objects.get(email="buyer.a@example.com")
        reply = self.b.post(messages_url, {"content": "沒有缺頁，保證完整", "recipient": buyer.pk})
        self.assertEqual(reply.status_code, 302)

        self.order_post(self.a, "order_pickup", self.order)
        self.assert_status(self.order, Status.AWAITING_CONFIRMATION)
        response = self.order_post(
            self.a, "order_dispute", self.order,
            {"reason": "收到的書缺了第 3 章", "photos": [image_upload("evidence.jpg")]},
        )
        self.assertEqual(messages_of(response, "error"), [])
        self.assert_status(self.order, Status.DISPUTED, Listing.Status.RESERVED)
        self.dispute = Dispute.objects.get(order=self.order)
        self.assertEqual(self.dispute.evidence.count(), 1)

    def step4(self):
        self.admin = self.admin_client()
        changelist = self.admin.get(DISPUTE_CHANGELIST)
        self.assertContains(changelist, reverse("admin:orders_dispute_change", args=[self.dispute.pk]))
        page = self.admin.get(reverse("admin:orders_dispute_change", args=[self.dispute.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "收到的書缺了第 3 章")
        for photo in self.listing.photos.all():
            self.assertContains(page, photo.image.url)
        for evidence in self.dispute.evidence.all():
            self.assertContains(page, reverse("orders:dispute_evidence", args=[evidence.pk]))
        self.assertContains(page, "請問書有缺頁嗎？")
        self.assertContains(page, "沒有缺頁，保證完整")

    def step5(self):
        response = self.run_admin_action(self.admin, DISPUTE_CHANGELIST, "rule_for_buyer", self.dispute)
        self.assertEqual(messages_of(response, "error"), [])
        self.assert_status(self.order, Status.CANCELLED, Listing.Status.ACTIVE)
        self.assertEqual(self.order.cancel_reason, Order.CancelReason.DISPUTE_FOR_BUYER)
        self.dispute.refresh_from_db()
        self.assertEqual(self.dispute.ruling, Dispute.Ruling.BUYER)
        log = AdminLog.objects.for_target(self.dispute).get()
        self.assertEqual(log.actor.email, "admin.quickstart@example.com")
        self.assertContains(self.admin.get(ADMIN_LOG_CHANGELIST), log.content)

    def step6(self):
        review_url = reverse("orders:order_review", args=[self.order.pk])
        for client in (self.a, self.b):
            response = client.post(review_url, {"stars": 1, "content": "已取消的訂單"}, follow=True)
            self.assertTrue(messages_of(response, "error"))
        self.assertFalse(Review.objects.filter(order=self.order).exists())

    def test_step1_seller_cancels_before_shipment(self):
        """步驟 1：訂單「待出貨」時 B 取消 → 訂單「已取消」，刊登回到「上架中」（OP-19）。"""
        self.run_steps(1)

    def test_step2_buyer_cannot_cancel_while_shipping(self):
        """步驟 2：訂單「運送中」時 A 嘗試取消 → 被拒絕（OP-19）。"""
        self.run_steps(2)

    def test_step3_buyer_opens_dispute_with_photo(self):
        """步驟 3：訂單「待確認收貨」時 A 提出爭議並附照片 → 訂單「爭議處理中」（OP-20）。"""
        self.run_steps(3)

    def test_step4_admin_sees_photos_evidence_and_messages(self):
        """步驟 4：管理員在後台開啟爭議案件 → 看得到刊登照片、爭議證據、站內訊息（OP-24）。"""
        self.run_steps(4)

    def test_step5_admin_rules_for_buyer(self):
        """步驟 5：管理員裁決買家有理 → 訂單「已取消」，刊登回到「上架中」，後台有操作紀錄（OP-24）。"""
        self.run_steps(5)

    def test_step6_cancelled_order_cannot_be_reviewed(self):
        """步驟 6：對已取消的訂單評價 → 被拒絕（OP-21）。"""
        self.run_steps(6)


# --- 情境 5：個資、權限與後台（SC-006、SC-007） ------------------------------


class Scenario5PrivacyPermissionAdminTests(QuickstartTestCase):
    """情境 5：收件資訊的可見範圍、後台權限、未驗證不能上架、圖片檢查、停權、刪除帳號。"""

    def setUp(self):
        super().setUp()
        self.a = self.member("buyer.a@example.com", "測試買家A")
        self.b = self.member("seller.b@example.com", "測試賣家B")

    def step1(self):
        self.listing = self.create_listing(self.b, title="測試用的資料庫系統")
        self.order = self.place_order(self.a, self.listing)
        self.ship(self.b, self.order)
        self.assert_status(self.order, Status.SHIPPING)
        page = self.detail(self.b, self.order)
        for value in RECIPIENT.values():
            self.assertContains(page, value)

    def step2(self):
        self.order_post(self.a, "order_pickup", self.order)
        self.order_post(self.a, "order_confirm", self.order)
        self.assert_status(self.order, Status.COMPLETED)
        page = self.detail(self.b, self.order)
        self.assertEqual(page.status_code, 200)
        for value in RECIPIENT.values():
            self.assertNotContains(page, value)
        self.assertIsNone(page.context["recipient"])

    def test_step1_seller_sees_recipient_while_shipping(self):
        """步驟 1：訂單「運送中」時 B 開啟訂單詳情 → 看得到 A 的收件資訊（OP-18）。"""
        self.run_steps(1)

    def test_step2_seller_cannot_see_recipient_after_completion(self):
        """步驟 2：訂單完成後 B 開啟訂單詳情 → 看不到 A 的收件資訊（OP-18）。"""
        self.run_steps(2)

    def test_step3_member_is_refused_by_admin(self):
        """步驟 3：A 開啟 /admin/ → 被拒絕（OP-22）。"""
        response = self.a.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("admin:login")))
        # 用 A 的帳號密碼登入後台也不行
        login = self.a.post(
            reverse("admin:login"), {"username": "buyer.a@example.com", "password": TEST_PASSWORD, "next": "/admin/"}
        )
        self.assertEqual(login.status_code, 200)
        self.assertTrue(login.context["form"].errors)
        self.assertEqual(self.a.get(USER_CHANGELIST).status_code, 302)

    def test_step4_unverified_user_cannot_create_listing(self):
        """步驟 4：未驗證 Email 的 C 嘗試建立刊登 → 被拒絕（OP-07、AI-01）。"""
        c = Client()
        self.register(c, "buyer.c@example.com", "測試買家C")  # 不開啟驗證信
        self.login(c, "buyer.c@example.com")
        before = Listing.objects.count()

        page = c.get(reverse("catalog:listing_create"), follow=True)
        self.assertIn("請先完成 Email 驗證，才能上架或下單。", messages_of(page, "error"))
        response = c.post(reverse("catalog:listing_create"), self.listing_form(self.next_isbn()), follow=True)
        self.assertIn("請先完成 Email 驗證，才能上架或下單。", messages_of(response, "error"))
        self.assertEqual(Listing.objects.count(), before)

    def test_step5_oversized_image_and_renamed_text_file_are_rejected_with_reason(self):
        """步驟 5：上傳 6 MB 的圖片、或改了副檔名的文字檔 → 被拒絕並說明原因（OP-07、AI-11）。"""
        cases = [
            ("6 MB 的圖片", oversized_image_upload(), "圖片不能超過 5 MB。"),
            ("改了副檔名的文字檔", renamed_text_upload(), "無法辨識的圖片檔，只接受 JPEG、PNG、WebP。"),
        ]
        for label, upload, reason in cases:
            with self.subTest(label):
                response = self.b.post(
                    reverse("catalog:listing_create"), self.listing_form(self.next_isbn(), photos=[upload])
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn(reason, response.context["listing_form"].errors["photos"])
                self.assertContains(response, reason)
        self.assertFalse(Listing.objects.exists())
        self.assertFalse(Book.objects.exists())

    def test_step6_admin_suspends_c(self):
        """步驟 6：管理員停權 C → C 無法登入，後台有操作紀錄（OP-26）。"""
        c = self.member("buyer.c@example.com", "測試買家C")
        user_c = User.objects.get(email="buyer.c@example.com")
        admin = self.admin_client()

        response = self.run_admin_action(admin, USER_CHANGELIST, "suspend", user_c)
        self.assertEqual(messages_of(response, "error"), [])
        user_c.refresh_from_db()
        self.assertFalse(user_c.is_active)

        # 已登入的工作階段也失效
        self.assertEqual(c.get(reverse("accounts:profile")).status_code, 302)
        login = c.post(reverse("accounts:login"), {"username": "buyer.c@example.com", "password": TEST_PASSWORD})
        self.assertEqual(login.status_code, 200)
        self.assertContains(login, "Email 或密碼不正確")
        self.assertEqual(c.get(reverse("accounts:profile")).status_code, 302)

        log = AdminLog.objects.for_target(user_c).get()
        self.assertEqual(log.actor.email, "admin.quickstart@example.com")
        self.assertContains(admin.get(ADMIN_LOG_CHANGELIST), log.content)

    def test_step7_account_deletion_refused_while_order_in_progress(self):
        """步驟 7：A 有進行中訂單時申請刪除帳號，管理員執行 → 被拒絕；訂單結束後再執行則成功（OP-27、AI-09）。"""
        listing = self.create_listing(self.b, title="測試用的編譯器設計")
        order = self.place_order(self.a, listing)
        self.assert_status(order, Status.AWAITING_SHIPMENT)

        # A 在個人檔案的「申請刪除帳號」頁送出申請（OP-05）
        self.assertEqual(self.a.get(reverse("accounts:delete_request")).status_code, 200)
        self.a.post(reverse("accounts:delete_request"))
        user_a = User.objects.get(email="buyer.a@example.com")
        self.assertIsNotNone(user_a.deletion_requested_at)

        admin = self.admin_client()
        refused = self.run_admin_action(admin, USER_CHANGELIST, "delete_account", user_a)
        self.assertEqual(len(messages_of(refused, "error")), 1)
        self.assertIn("進行中的訂單", messages_of(refused, "error")[0])
        self.assertTrue(User.objects.filter(pk=user_a.pk).exists())

        # 訂單結束（A 在出貨前取消）後再執行
        self.order_post(self.a, "order_cancel", order)
        self.assert_status(order, Status.CANCELLED, Listing.Status.ACTIVE)
        done = self.run_admin_action(admin, USER_CHANGELIST, "delete_account", user_a)
        self.assertEqual(messages_of(done, "error"), [])
        self.assertFalse(User.objects.filter(pk=user_a.pk).exists())
        # 訂單紀錄保留，買家欄位為空（Q-02）
        order.refresh_from_db()
        self.assertIsNone(order.buyer)
        self.assertTrue(AdminLog.objects.filter(target_id=user_a.pk, content__contains="執行刪除帳號申請").exists())
        login = Client().post(
            reverse("accounts:login"), {"username": "buyer.a@example.com", "password": TEST_PASSWORD}
        )
        self.assertEqual(login.status_code, 200)


# --- 情境 6：搜尋、訊息與通知（SC-005） --------------------------------------


class Scenario6SearchMessagesNotificationsTests(QuickstartTestCase):
    """情境 6：搜尋與篩選、針對刊登傳訊息、收藏書目後收到到貨通知。"""

    def setUp(self):
        super().setUp()
        self.a = self.member("buyer.a@example.com", "測試買家A")
        self.b = self.member("seller.b@example.com", "測試賣家B")
        self.c = self.member("buyer.c@example.com", "測試買家C")
        self.textbook = self.create_listing(
            self.b, isbn="9780000900011", title="測試量子力學講義", author="林虛構", category="textbook", price=250
        )
        self.novel = self.create_listing(
            self.b, isbn="9780000900028", title="測試海邊的長篇小說", author="陳假名", category="fiction", price=480
        )
        self.computing = self.create_listing(
            self.b, isbn="9780000900035", title="測試程式設計入門", author="王範例", category="computing", price=900
        )

    def search(self, **params):
        response = self.a.get(reverse("catalog:home"), params)
        self.assertEqual(response.status_code, 200)
        return response, list(response.context["listings"])

    def assert_only(self, params, expected):
        response, found = self.search(**params)
        self.assertEqual(found, expected, params)
        for listing in [self.textbook, self.novel, self.computing]:
            if listing in expected:
                self.assertContains(response, listing.book.title)
            else:
                self.assertNotContains(response, listing.book.title)

    def test_step1_search_by_title_author_and_isbn(self):
        """步驟 1：依書名、作者、ISBN 各搜尋一次 → 只出現符合條件的刊登（OP-10）。"""
        cases = {
            "書名": ({"q": "量子力學"}, [self.textbook]),
            "作者": ({"q": "陳假名"}, [self.novel]),
            "ISBN": ({"q": "9780000900035"}, [self.computing]),
            "ISBN（含連字號）": ({"q": "978-0-000-90003-5"}, [self.computing]),
        }
        for label, (params, expected) in cases.items():
            with self.subTest(label):
                self.assert_only(params, expected)

    def test_step2_filter_by_category_and_price(self):
        """步驟 2：依分類、價格篩選 → 只保留符合條件的刊登（OP-11）。"""
        cases = {
            "分類": ({"category": "fiction"}, [self.novel]),
            "最低價": ({"min_price": 400}, [self.computing, self.novel]),
            "最高價": ({"max_price": 300}, [self.textbook]),
            "價格區間": ({"min_price": 300, "max_price": 500}, [self.novel]),
            "分類加價格": ({"category": "computing", "max_price": 500}, []),
        }
        for label, (params, expected) in cases.items():
            with self.subTest(label):
                self.assert_only(params, expected)

    def test_step3_buyer_messages_seller_and_seller_sees_it(self):
        """步驟 3：A 對 B 的刊登傳訊息 → B 看得到訊息與所屬刊登（OP-28）。"""
        url = reverse("messaging:listing_messages", args=[self.textbook.pk])
        detail = self.a.get(reverse("catalog:listing_detail", args=[self.textbook.pk]))
        self.assertContains(detail, url)
        response = self.a.post(url, {"content": "請問講義有筆記嗎？"})
        self.assertEqual(response.status_code, 302)
        message = Message.objects.get()
        self.assertEqual(message.recipient.email, "seller.b@example.com")
        self.assertEqual(message.listing, self.textbook)

        # B 從自己的刊登詳情看到有人提問，進入訊息頁
        seller_detail = self.b.get(reverse("catalog:listing_detail", args=[self.textbook.pk]))
        self.assertContains(seller_detail, "查看買家的提問（1 位）")
        page = self.b.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "請問講義有筆記嗎？")
        self.assertContains(page, "測試量子力學講義")
        self.assertEqual(page.context["listing"], self.textbook)
        # 其他人看不到這則訊息
        self.assertNotContains(self.c.get(url), "請問講義有筆記嗎？")

    def test_step4_favorite_with_notify_then_new_listing_notifies_once(self):
        """步驟 4：C 收藏某書目並開啟通知，B 上架同書目 → C 的站內通知出現一則（OP-29 至 OP-31）。"""
        book = self.novel.book
        response = self.c.post(
            reverse("favorites:favorite_add", args=[book.isbn]), {"notify": "on"}, follow=True
        )
        self.assertEqual(messages_of(response, "error"), [])
        self.assertTrue(self.c.get(reverse("favorites:favorite_list")).context["favorites"].get(book=book).notify)
        self.assertEqual(len(self.c.get(reverse("favorites:notification_list")).context["notifications"]), 0)

        second_copy = self.create_listing(self.b, isbn=book.isbn, price=420)
        self.assertEqual(second_copy.book, book)

        page = self.c.get(reverse("favorites:notification_list"))
        notifications = page.context["notifications"]
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0].listing, second_copy)
        self.assertContains(page, "測試海邊的長篇小說")
        self.assertEqual(Notification.objects.filter(recipient__email="buyer.c@example.com").count(), 1)
        # 沒有收藏的 A、上架的 B 都沒有通知
        self.assertEqual(Notification.objects.exclude(recipient__email="buyer.c@example.com").count(), 0)
