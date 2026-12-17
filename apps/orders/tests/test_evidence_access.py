"""爭議證據照片的存取權限：照片可能含個資，只有該訂單的買家、賣家與管理員看得到。"""

import shutil
import tempfile

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.tests.factories import make_admin, make_user
from apps.catalog.tests.test_validators import make_image
from apps.orders.models import DisputeEvidence
from apps.orders.tests.factories import make_dispute

TEMP_MEDIA = tempfile.mkdtemp()


def tearDownModule():
    shutil.rmtree(TEMP_MEDIA, ignore_errors=True)


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class DisputeEvidenceAccessTests(TestCase):
    def setUp(self):
        self.dispute = make_dispute()
        self.evidence = DisputeEvidence.objects.create(dispute=self.dispute, image=make_image("PNG", "evidence.png"))
        self.url = reverse("orders:dispute_evidence", args=[self.evidence.pk])

    def assert_served(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertIn("private", response["Cache-Control"])
        self.assertTrue(b"".join(response.streaming_content).startswith(b"\x89PNG"))

    def test_buyer_seller_and_admin_can_view(self):
        order = self.dispute.order
        for user in [order.buyer, order.seller, make_admin()]:
            with self.subTest(user=user.email):
                self.client.force_login(user)
                self.assert_served(self.client.get(self.url))

    def test_other_member_is_refused(self):
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_visitor_is_sent_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_missing_evidence_is_404(self):
        self.client.force_login(self.dispute.order.buyer)
        self.assertEqual(self.client.get(reverse("orders:dispute_evidence", args=[999999])).status_code, 404)

    def test_missing_file_is_404(self):
        self.evidence.image.delete(save=False)
        self.client.force_login(self.dispute.order.buyer)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_order_page_uses_the_protected_url(self):
        self.client.force_login(self.dispute.order.buyer)
        response = self.client.get(reverse("orders:order_detail", args=[self.dispute.order.pk]))
        self.assertContains(response, self.url)
        self.assertNotContains(response, self.evidence.image.url)
