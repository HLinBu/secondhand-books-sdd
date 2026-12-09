"""Implement-3 程式審查找到的問題的回歸測試（docs/reviews/10-implement-3.md）。"""

import shutil
import tempfile

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.tests.factories import make_user
from apps.catalog.models import Listing, ListingPhoto
from apps.catalog.tests.factories import make_listing
from apps.catalog.tests.test_validators import make_image
from apps.messaging.models import Message

from .factories import make_message

TEMP_MEDIA = tempfile.mkdtemp()


def tearDownModule():
    shutil.rmtree(TEMP_MEDIA, ignore_errors=True)


class NonAsciiRecipientTests(TestCase):
    """賣家送出「²」這類非 ASCII 數字當收件者時，顯示錯誤而不是 500。"""

    def test_superscript_digit_is_rejected_without_error(self):
        listing = make_listing()
        make_message(listing, make_user(), listing.seller)
        self.client.force_login(listing.seller)

        response = self.client.post(
            reverse("messaging:listing_messages", args=[listing.pk]), {"recipient": "²", "content": "你好"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Message.objects.count(), 1)


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class WithdrawnListingPhotoTests(TestCase):
    """已下架的刊登：還有訊息往來的買家可以看訊息，但看不到刊登的實拍照片。"""

    def setUp(self):
        self.listing = make_listing(status=Listing.Status.WITHDRAWN)
        self.photo = ListingPhoto.objects.create(listing=self.listing, image=make_image("PNG", "photo.png"))
        self.buyer = make_user()
        make_message(self.listing, self.buyer, self.listing.seller)
        self.url = reverse("messaging:listing_messages", args=[self.listing.pk])

    def test_buyer_does_not_see_the_photo(self):
        self.client.force_login(self.buyer)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.photo.image.url)

    def test_seller_still_sees_the_photo(self):
        self.client.force_login(self.listing.seller)
        self.assertContains(self.client.get(self.url), self.photo.image.url)
