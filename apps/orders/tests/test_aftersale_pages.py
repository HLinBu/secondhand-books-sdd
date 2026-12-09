"""US5、US6 的頁面：評價、出貨前取消、提出爭議（OP-19 至 OP-21）。"""

import datetime
import io
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from PIL import Image

from apps.accounts.tests.factories import make_user
from apps.catalog.models import Listing
from apps.orders.models import Dispute, Order, Review

from .factories import make_dispute, make_order
from .test_order_pages import OrderPageTestCase, make_shipment, order_url

Status = Order.Status


def make_photo(name="evidence.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def make_completed_order(days_ago=0):
    """完成時間以現在為準，評價期限的測試才不會隨日期失效。"""
    return make_order(status=Status.COMPLETED, completed_at=timezone.now() - datetime.timedelta(days=days_ago))


class ReviewPageTests(OrderPageTestCase):
    """OP-21：訂單完成後 14 天內互評。"""

    def setUp(self):
        self.order = make_completed_order()
        self.url = order_url("order_review", self.order)

    def test_detail_shows_review_button_to_both_parties(self):
        for user in [self.order.buyer, self.order.seller]:
            with self.subTest(user=user):
                self.client.force_login(user)
                self.assertContains(self.client.get(order_url("order_detail", self.order)), self.url)

    def test_buyer_sees_the_form(self):
        self.client.force_login(self.order.buyer)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="stars"')

    def test_buyer_reviews_the_seller(self):
        self.client.force_login(self.order.buyer)
        response = self.client.post(self.url, {"stars": "5", "content": "出貨很快"})
        self.assertRedirects(response, order_url("order_detail", self.order))
        review = Review.objects.get()
        self.assertEqual(review.reviewer, self.order.buyer)
        self.assertEqual(review.reviewee, self.order.seller)
        self.assertEqual(review.stars, 5)
        self.assertEqual(review.content, "出貨很快")

    def test_seller_reviews_the_buyer_without_content(self):
        self.client.force_login(self.order.seller)
        self.client.post(self.url, {"stars": "4"})
        review = Review.objects.get()
        self.assertEqual(review.reviewee, self.order.buyer)
        self.assertEqual(review.stars, 4)

    def test_detail_shows_existing_reviews_and_hides_the_button_after_reviewing(self):
        self.client.force_login(self.order.buyer)
        self.client.post(self.url, {"stars": "5", "content": "出貨很快"})
        response = self.client.get(order_url("order_detail", self.order))
        self.assertContains(response, "出貨很快")
        self.assertNotContains(response, self.url)
        # 對方還沒評價，仍然看得到評價按鈕
        self.client.force_login(self.order.seller)
        self.assertContains(self.client.get(order_url("order_detail", self.order)), self.url)

    def test_stars_out_of_range_are_rejected(self):
        """AI-04：星等 1 到 5。"""
        self.client.force_login(self.order.buyer)
        for stars in ["0", "6", "", "abc"]:
            with self.subTest(stars=stars):
                response = self.client.post(self.url, {"stars": stars, "content": "測試評價"})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors["stars"])
        self.assertFalse(Review.objects.exists())

    def test_second_review_is_rejected(self):
        self.client.force_login(self.order.buyer)
        self.client.post(self.url, {"stars": "5"})
        response = self.client.post(self.url, {"stars": "1"}, follow=True)
        self.assertRedirects(response, order_url("order_detail", self.order))
        self.assertContains(response, "你已經評價過這筆訂單")
        self.assertEqual(Review.objects.get().stars, 5)
        self.assertRedirects(self.client.get(self.url), order_url("order_detail", self.order))

    def test_review_after_fourteen_days_is_rejected(self):
        order = make_completed_order(days_ago=14)
        self.client.force_login(order.buyer)
        self.assertNotContains(self.client.get(order_url("order_detail", order)), order_url("order_review", order))
        response = self.client.post(order_url("order_review", order), {"stars": "5"}, follow=True)
        self.assertContains(response, "已超過評價期限")
        self.assertFalse(Review.objects.exists())

    def test_cancelled_order_cannot_be_reviewed(self):
        order = make_order(status=Status.CANCELLED)
        self.client.force_login(order.buyer)
        self.assertNotContains(self.client.get(order_url("order_detail", order)), order_url("order_review", order))
        response = self.client.post(order_url("order_review", order), {"stars": "5"}, follow=True)
        self.assertContains(response, "只有已完成的訂單可以評價")
        self.assertFalse(Review.objects.exists())

    def test_outsider_and_anonymous_are_refused(self):
        self.assertLoginRequired(self.client.post(self.url, {"stars": "5"}))
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"stars": "5"}).status_code, 403)
        self.assertFalse(Review.objects.exists())

    def test_review_from_deleted_reviewer_is_still_shown(self):
        """Q-02：評價者刪除帳號後，評價還在。"""
        self.client.force_login(self.order.seller)
        self.client.post(self.url, {"stars": "3", "content": "交易順利"})
        buyer = self.order.buyer
        self.order.seller.delete()
        self.client.force_login(buyer)
        response = self.client.get(order_url("order_detail", self.order))
        self.assertContains(response, "交易順利")
        self.assertContains(response, "已刪除的使用者")


class CancelPageTests(OrderPageTestCase):
    """OP-19：出貨前取消。"""

    def setUp(self):
        self.order = make_order(status=Status.AWAITING_SHIPMENT)
        self.url = order_url("order_cancel", self.order)

    def test_get_shows_confirmation_without_cancelling(self):
        self.client.force_login(self.order.buyer)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.order.listing.book.title)
        self.assertStatus(self.order, Status.AWAITING_SHIPMENT)

    def test_buyer_and_seller_cancel_with_their_own_reason(self):
        cases = [
            ("buyer", Order.CancelReason.BUYER_BEFORE_SHIPMENT),
            ("seller", Order.CancelReason.SELLER_BEFORE_SHIPMENT),
        ]
        for role, reason in cases:
            with self.subTest(role=role):
                order = make_order(status=Status.AWAITING_SHIPMENT)
                self.client.force_login(getattr(order, role))
                response = self.client.post(order_url("order_cancel", order))
                self.assertRedirects(response, order_url("order_detail", order))
                self.assertStatus(order, Status.CANCELLED)
                self.assertEqual(order.cancel_reason, reason)
                self.assertIsNotNone(order.cancelled_at)
                self.assertEqual(order.listing.status, Listing.Status.ACTIVE)

    def test_cannot_cancel_after_shipment(self):
        """FR-027：出貨後不能取消。"""
        order = make_order(status=Status.SHIPPING)
        make_shipment(order)
        self.client.force_login(order.buyer)
        self.assertRedirects(self.client.get(order_url("order_cancel", order)), order_url("order_detail", order))
        response = self.client.post(order_url("order_cancel", order), follow=True)
        self.assertContains(response, "「運送中」的訂單不能執行「出貨前取消（買家）」")
        self.assertStatus(order, Status.SHIPPING)
        self.assertEqual(order.listing.status, Listing.Status.RESERVED)

    def test_outsider_and_anonymous_are_refused(self):
        self.assertLoginRequired(self.client.post(self.url))
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.assertStatus(self.order, Status.AWAITING_SHIPMENT)


class DisputePageTests(OrderPageTestCase):
    """OP-20：提出爭議，附 1 到 5 張證據照片。"""

    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)

        self.order = make_order(status=Status.AWAITING_CONFIRMATION)
        make_shipment(self.order, picked_up_at=timezone.now())
        self.url = order_url("order_dispute", self.order)

    def post(self, photos, reason="書況與描述不符", **kwargs):
        return self.client.post(self.url, {"reason": reason, "photos": photos}, **kwargs)

    def test_buyer_sees_the_form(self):
        self.client.force_login(self.order.buyer)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="photos"')
        self.assertContains(response, "multipart/form-data")

    def test_buyer_opens_dispute_with_evidence(self):
        self.client.force_login(self.order.buyer)
        response = self.post([make_photo("a.png"), make_photo("b.png")])
        self.assertRedirects(response, order_url("order_detail", self.order))
        self.assertStatus(self.order, Status.DISPUTED)
        dispute = Dispute.objects.get()
        self.assertEqual(dispute.order, self.order)
        self.assertEqual(dispute.reason, "書況與描述不符")
        self.assertEqual(dispute.evidence.count(), 2)
        self.assertEqual(dispute.ruling, "")
        self.assertEqual(self.order.listing.status, Listing.Status.RESERVED)

    def test_invalid_evidence_changes_nothing(self):
        """AI-11、NFR-005：1 到 5 張，只接受圖片。"""
        not_an_image = SimpleUploadedFile("fake.jpg", b"not an image", content_type="image/jpeg")
        self.client.force_login(self.order.buyer)
        cases = [("沒有照片", []), ("6 張", [make_photo(f"{n}.png") for n in range(6)]), ("不是圖片", [not_an_image])]
        for label, photos in cases:
            with self.subTest(label):
                response = self.post(photos)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors)
        self.assertStatus(self.order, Status.AWAITING_CONFIRMATION)
        self.assertFalse(Dispute.objects.exists())

    def test_reason_is_required(self):
        self.client.force_login(self.order.buyer)
        response = self.post([make_photo()], reason="  ")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["reason"])
        self.assertStatus(self.order, Status.AWAITING_CONFIRMATION)
        self.assertFalse(Dispute.objects.exists())

    def test_seller_cannot_open_dispute(self):
        self.client.force_login(self.order.seller)
        self.assertRedirects(self.client.get(self.url), order_url("order_detail", self.order))
        response = self.post([make_photo()], follow=True)
        self.assertContains(response, "只有這筆訂單的買家可以執行這個操作")
        self.assertStatus(self.order, Status.AWAITING_CONFIRMATION)
        self.assertFalse(Dispute.objects.exists())

    def test_dispute_only_from_awaiting_confirmation(self):
        order = make_order(status=Status.SHIPPING)
        make_shipment(order)
        self.client.force_login(order.buyer)
        url = order_url("order_dispute", order)
        self.assertRedirects(self.client.get(url), order_url("order_detail", order))
        response = self.client.post(url, {"reason": "書況與描述不符", "photos": [make_photo()]}, follow=True)
        self.assertContains(response, "「運送中」的訂單不能執行「買家提出爭議」")
        self.assertStatus(order, Status.SHIPPING)
        self.assertFalse(Dispute.objects.exists())

    def test_outsider_and_anonymous_are_refused(self):
        self.assertLoginRequired(self.post([make_photo()]))
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.post([make_photo()]).status_code, 403)
        self.assertStatus(self.order, Status.AWAITING_CONFIRMATION)
        self.assertFalse(Dispute.objects.exists())

    def test_detail_shows_the_dispute_to_both_parties(self):
        dispute = make_dispute(reason="內頁缺了三頁")
        for user in [dispute.order.buyer, dispute.order.seller]:
            with self.subTest(user=user):
                self.client.force_login(user)
                response = self.client.get(order_url("order_detail", dispute.order))
                self.assertContains(response, "爭議處理中")
                self.assertContains(response, "內頁缺了三頁")
