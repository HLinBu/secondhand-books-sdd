import tempfile

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.tests.factories import make_admin, make_user
from apps.backoffice.models import AdminLog
from apps.catalog.models import Listing, ListingPhoto
from apps.catalog.tests.test_validators import make_image
from apps.messaging.tests.factories import make_message
from apps.orders.models import Dispute, DisputeEvidence, Order
from apps.orders.tests.factories import make_dispute, make_order

CHANGELIST = reverse("admin:orders_dispute_changelist")


def detail_url(dispute):
    return reverse("admin:orders_dispute_change", args=[dispute.pk])


def error_messages(response):
    """動作執行後，回到清單頁時顯示給管理員的錯誤訊息。"""
    return [str(message) for message in response.context["messages"] if message.level_tag == "error"]


class DisputeDetailPageTests(TestCase):
    """OP-24：裁決前，管理員在爭議頁面看得到刊登照片、爭議證據與該刊登的站內訊息（FR-025）。"""

    def setUp(self):
        # 測試用的圖片寫到暫存資料夾，不寫進專案的 media/
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)

        self.client.force_login(make_admin())
        self.dispute = make_dispute(reason="收到的書缺頁")
        self.photo = ListingPhoto.objects.create(
            listing=self.dispute.order.listing, image=make_image("PNG", "listing.png")
        )
        self.evidence = DisputeEvidence.objects.create(dispute=self.dispute, image=make_image("PNG", "evidence.png"))

    def test_shows_listing_photos_evidence_and_messages(self):
        response = self.client.get(detail_url(self.dispute))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "收到的書缺頁")
        self.assertContains(response, self.photo.image.url)
        self.assertContains(response, reverse("orders:dispute_evidence", args=[self.evidence.pk]))
        # 這筆刊登還沒有站內訊息
        self.assertContains(response, "無訊息")

    def test_shows_every_message_of_the_listing(self):
        order = self.dispute.order
        make_message(order.listing, order.buyer, order.seller, "請問有缺頁嗎？")
        make_message(order.listing, order.seller, order.buyer, "沒有缺頁，<b>保證</b>完整")
        other = make_order()
        make_message(other.listing, other.buyer, other.seller, "別筆刊登的訊息")

        response = self.client.get(detail_url(self.dispute))
        self.assertContains(response, "請問有缺頁嗎？")
        self.assertContains(response, "沒有缺頁，&lt;b&gt;保證&lt;/b&gt;完整")  # 內容經過跳脫
        self.assertNotContains(response, "別筆刊登的訊息")
        self.assertNotContains(response, "無訊息")

    def test_messages_of_deleted_users_show_a_placeholder(self):
        order = self.dispute.order
        make_message(order.listing, None, order.seller, "帳號已刪除的人問的問題")
        response = self.client.get(detail_url(self.dispute))
        self.assertContains(response, "帳號已刪除的人問的問題")
        self.assertContains(response, "已刪除的使用者")

    def test_shows_the_order_and_both_parties(self):
        response = self.client.get(detail_url(self.dispute))
        order = self.dispute.order
        self.assertContains(response, order.buyer.email)
        self.assertContains(response, order.seller.email)
        self.assertContains(response, "爭議處理中")

    def test_does_not_show_photos_of_other_listings_or_disputes(self):
        other = make_dispute()
        other_photo = ListingPhoto.objects.create(listing=other.order.listing, image=make_image("PNG", "other.png"))
        other_evidence = DisputeEvidence.objects.create(dispute=other, image=make_image("PNG", "other-evidence.png"))
        response = self.client.get(detail_url(self.dispute))
        self.assertNotContains(response, other_photo.image.url)
        self.assertNotContains(response, reverse("orders:dispute_evidence", args=[other_evidence.pk]))


class RuleDisputeActionTests(TestCase):
    """OP-24：後台的裁決動作。規則在 backoffice.operations，這裡測後台頁面有接上。"""

    def setUp(self):
        self.admin = make_admin()
        self.client.force_login(self.admin)
        self.dispute = make_dispute()
        self.order = self.dispute.order

    def rule(self, action, *disputes):
        """在清單頁勾選 disputes 後執行裁決動作，回傳動作完成後重新顯示的清單頁。"""
        data = {"action": action, "_selected_action": [dispute.pk for dispute in disputes]}
        return self.client.post(CHANGELIST, data, follow=True)

    def test_changelist_offers_exactly_the_two_rulings(self):
        response = self.client.get(CHANGELIST)
        choices = dict(response.context["action_form"].fields["action"].choices)
        choices.pop("", None)
        self.assertEqual(choices, {"rule_for_seller": "裁決賣家有理", "rule_for_buyer": "裁決買家有理"})

    def test_ruling_for_seller_completes_order_and_sells_listing(self):
        response = self.rule("rule_for_seller", self.dispute)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(error_messages(response), [])
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.COMPLETED)
        self.assertIsNotNone(self.order.completed_at)
        self.assertEqual(self.order.listing.status, Listing.Status.SOLD)

    def test_ruling_for_buyer_cancels_order_and_relists_listing(self):
        response = self.rule("rule_for_buyer", self.dispute)
        self.assertEqual(error_messages(response), [])
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.CANCELLED)
        self.assertEqual(self.order.cancel_reason, Order.CancelReason.DISPUTE_FOR_BUYER)
        self.assertEqual(self.order.listing.status, Listing.Status.ACTIVE)

    def test_ruling_records_who_ruled_and_when(self):
        self.rule("rule_for_buyer", self.dispute)
        self.dispute.refresh_from_db()
        self.assertEqual(self.dispute.ruling, Dispute.Ruling.BUYER)
        self.assertEqual(self.dispute.ruled_by, self.admin)
        self.assertIsNotNone(self.dispute.ruled_at)

    def test_each_ruling_writes_one_admin_log(self):
        other = make_dispute()
        self.rule("rule_for_seller", self.dispute)
        self.rule("rule_for_buyer", other)
        for dispute in [self.dispute, other]:
            with self.subTest(dispute=dispute.pk):
                log = AdminLog.objects.for_target(dispute).get()
                self.assertEqual(log.actor, self.admin)
        self.assertEqual(AdminLog.objects.count(), 2)

    def test_ruled_dispute_cannot_be_ruled_again(self):
        self.rule("rule_for_seller", self.dispute)
        response = self.rule("rule_for_buyer", self.dispute)
        self.assertEqual(len(error_messages(response)), 1)
        self.assertIn("已經裁決", error_messages(response)[0])
        self.dispute.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.dispute.ruling, Dispute.Ruling.SELLER)
        self.assertEqual(self.order.status, Order.Status.COMPLETED)
        self.assertEqual(AdminLog.objects.count(), 1)

    def test_refused_dispute_does_not_block_the_others(self):
        ruled = make_dispute()
        self.rule("rule_for_seller", ruled)
        response = self.rule("rule_for_buyer", ruled, self.dispute)
        self.assertEqual(len(error_messages(response)), 1)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.CANCELLED)

    def test_dispute_whose_order_is_no_longer_disputed_is_refused_with_a_message(self):
        stale = make_dispute(order=make_order(status=Order.Status.COMPLETED))
        response = self.rule("rule_for_buyer", stale)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(error_messages(response)), 1)
        stale.refresh_from_db()
        self.assertEqual(stale.ruling, "")
        self.assertFalse(AdminLog.objects.exists())

    def test_member_cannot_rule(self):
        self.client.force_login(make_user())
        response = self.rule("rule_for_buyer", self.dispute)
        self.assertIn("/admin/login/", response.redirect_chain[0][0])
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DISPUTED)
        self.assertFalse(AdminLog.objects.exists())


class DisputeFormIsReadOnlyTests(TestCase):
    """裁決結果、裁決者、裁決時間只能由裁決動作寫入；爭議不能在後台新增、修改、刪除。"""

    def setUp(self):
        self.admin = make_admin()
        self.client.force_login(self.admin)
        self.dispute = make_dispute()

    def test_ruling_cannot_be_set_through_the_form(self):
        response = self.client.post(
            detail_url(self.dispute),
            {"reason": "竄改", "ruling": Dispute.Ruling.BUYER, "ruled_by": self.admin.pk},
        )
        self.assertEqual(response.status_code, 403)
        self.dispute.refresh_from_db()
        self.assertEqual(self.dispute.ruling, "")
        self.assertIsNone(self.dispute.ruled_by)
        self.assertEqual(self.dispute.reason, "書況與描述不符")
        self.assertEqual(self.dispute.order.status, Order.Status.DISPUTED)

    def test_detail_page_has_no_editable_fields(self):
        response = self.client.get(detail_url(self.dispute))
        for field in ["reason", "ruling", "ruled_by", "ruled_at", "order"]:
            with self.subTest(field=field):
                self.assertNotContains(response, f'name="{field}"')

    def test_cannot_add(self):
        self.assertEqual(self.client.get(reverse("admin:orders_dispute_add")).status_code, 403)

    def test_cannot_delete(self):
        response = self.client.post(reverse("admin:orders_dispute_delete", args=[self.dispute.pk]), {"post": "yes"})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Dispute.objects.filter(pk=self.dispute.pk).exists())
