"""跨模組的完整流程：從註冊到互評，以及取消後重新上架、爭議的提出。

每個步驟都只透過頁面（網址與表單）進行，用來確認 accounts、catalog、orders 接得起來。
各步驟的細節規則由各 app 自己的測試負責。
"""

import io
import re
import tempfile

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.catalog.models import Listing
from apps.orders.models import Order, Review, Shipment
from apps.orders.services import average_rating_for

PASSWORD = "Test-pass-123"


def photo(name="photo.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (20, 30), "teal").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


# 流程會真的註冊與登入多次；換成較快的雜湊演算法，只影響這個測試的執行時間
@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class MarketplaceFlowTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)

    # --- 各步驟 ---------------------------------------------------------------

    def register_and_verify(self, email, nickname):
        """OP-01、OP-02：註冊後點驗證信裡的連結。"""
        response = self.client.post(
            reverse("accounts:register"),
            {"email": email, "nickname": nickname, "password1": PASSWORD, "password2": PASSWORD},
        )
        self.assertEqual(response.status_code, 302, response.content.decode()[:500])
        link = re.search(r"http://testserver(\S+)", mail.outbox[-1].body).group(1)
        self.assertContains(self.client.get(link), "驗證")

    def login(self, email):
        self.client.post(reverse("accounts:logout"))
        response = self.client.post(reverse("accounts:login"), {"username": email, "password": PASSWORD})
        self.assertEqual(response.status_code, 302)

    def create_listing(self, isbn="9780000000017", price=350):
        """OP-07：上架。"""
        response = self.client.post(
            reverse("catalog:listing_create"),
            {
                "isbn": isbn,
                "title": "測試用的作業系統概論",
                "author": "測試作者",
                "publisher": "測試出版社",
                "edition": "三版",
                "category": "textbook",
                "condition_note": "封面有摺痕，內頁無劃記",
                "price": price,
                "photos": [photo("a.png"), photo("b.png")],
            },
        )
        self.assertEqual(response.status_code, 302, response.content.decode()[:800])
        return Listing.objects.latest("pk")

    def place_order(self, listing):
        """OP-13：下單。"""
        response = self.client.post(
            reverse("orders:order_create", args=[listing.pk]),
            {"name": "測試收件人", "phone": "0900000000", "address_or_store": "測試門市"},
        )
        self.assertEqual(response.status_code, 302, response.content.decode()[:800])
        return Order.objects.latest("pk")

    def post_ok(self, name, order, data=None):
        response = self.client.post(reverse(name, args=[order.pk]), data or {})
        self.assertEqual(response.status_code, 302, response.content.decode()[:800])

    # --- 流程 -----------------------------------------------------------------

    def test_register_list_order_ship_receive_and_review(self):
        self.register_and_verify("seller@example.com", "測試賣家B")
        self.register_and_verify("buyer@example.com", "測試買家A")

        self.login("seller@example.com")
        listing = self.create_listing()
        self.assertEqual(listing.photos.count(), 2)

        # 買家找得到這本書，並從刊登詳情下單（OP-10、OP-12）
        self.login("buyer@example.com")
        self.assertContains(self.client.get(reverse("catalog:home"), {"q": "作業系統"}), "測試用的作業系統概論")
        detail = self.client.get(reverse("catalog:listing_detail", args=[listing.pk]))
        self.assertContains(detail, reverse("orders:order_create", args=[listing.pk]))
        order = self.place_order(listing)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.RESERVED)
        self.assertNotContains(self.client.get(reverse("catalog:home"), {"q": "作業系統"}), "測試用的作業系統概論")

        # 賣家看得到收件資訊並出貨（OP-18、OP-14）
        self.login("seller@example.com")
        self.assertContains(self.client.get(reverse("orders:order_detail", args=[order.pk])), "0900000000")
        self.post_ok(
            "orders:order_ship", order, {"method": Shipment.Method.HOME_DELIVERY, "tracking_number": "TEST-0001"}
        )

        # 買家取貨、確認收貨（OP-15、OP-16）
        self.login("buyer@example.com")
        self.post_ok("orders:order_pickup", order)
        self.post_ok("orders:order_confirm", order)
        order.refresh_from_db()
        listing.refresh_from_db()
        self.assertEqual(order.status, Order.Status.COMPLETED)
        self.assertEqual(listing.status, Listing.Status.SOLD)

        # 互評（OP-21）；完成後賣家看不到收件資訊（NFR-007）
        self.post_ok("orders:order_review", order, {"stars": 5, "content": "出貨很快"})
        self.login("seller@example.com")
        self.post_ok("orders:order_review", order, {"stars": 4, "content": "付款乾脆"})
        self.assertEqual(Review.objects.filter(order=order).count(), 2)
        self.assertEqual(average_rating_for(order.seller), 5.0)
        self.assertNotContains(self.client.get(reverse("orders:order_detail", args=[order.pk])), "0900000000")
        self.assertContains(self.client.get(reverse("accounts:profile")), "5")

    def test_cancelled_order_puts_listing_back_on_sale(self):
        self.register_and_verify("seller@example.com", "測試賣家B")
        self.register_and_verify("buyer@example.com", "測試買家A")
        self.register_and_verify("buyer2@example.com", "測試買家C")

        self.login("seller@example.com")
        listing = self.create_listing()
        self.login("buyer@example.com")
        order = self.place_order(listing)
        self.post_ok("orders:order_cancel", order)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.cancel_reason, Order.CancelReason.BUYER_BEFORE_SHIPMENT)

        # 取消後另一位買家可以下單（FR-015）
        self.login("buyer2@example.com")
        self.assertContains(self.client.get(reverse("catalog:home")), "測試用的作業系統概論")
        second = self.place_order(listing)
        self.assertNotEqual(second.pk, order.pk)
        self.assertEqual(Order.objects.filter(listing=listing).in_progress().count(), 1)

    def test_buyer_opens_dispute_after_pickup(self):
        self.register_and_verify("seller@example.com", "測試賣家B")
        self.register_and_verify("buyer@example.com", "測試買家A")
        self.login("seller@example.com")
        listing = self.create_listing()
        self.login("buyer@example.com")
        order = self.place_order(listing)
        self.login("seller@example.com")
        self.post_ok(
            "orders:order_ship", order, {"method": Shipment.Method.CONVENIENCE_STORE, "tracking_number": "TEST-0002"}
        )
        self.login("buyer@example.com")
        self.post_ok("orders:order_pickup", order)
        self.post_ok("orders:order_dispute", order, {"reason": "書況與描述不符", "photos": [photo("evidence.png")]})
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.DISPUTED)
        self.assertEqual(order.dispute.evidence.count(), 1)

    def test_unverified_user_cannot_sell_or_buy(self):
        self.register_and_verify("seller@example.com", "測試賣家B")
        self.login("seller@example.com")
        listing = self.create_listing()

        # 註冊但沒有點驗證連結
        self.client.post(reverse("accounts:logout"))
        self.client.post(
            reverse("accounts:register"),
            {"email": "new@example.com", "nickname": "未驗證", "password1": PASSWORD, "password2": PASSWORD},
        )
        self.login("new@example.com")
        self.client.post(
            reverse("orders:order_create", args=[listing.pk]),
            {"name": "測試收件人", "phone": "0900000000", "address_or_store": "測試門市"},
        )
        self.assertFalse(Order.objects.exists())
        self.assertEqual(self.client.get(reverse("catalog:listing_create")).status_code, 302)
        self.assertEqual(Listing.objects.count(), 1)
