"""程式審查找到的問題的回歸測試：上傳檔名、ISBN 正規化、失敗時的檔案清理、會造成 500 的輸入。"""

import io
import re
import tempfile
from pathlib import Path
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.accounts.tests.factories import make_user
from apps.catalog.models import Book, Listing
from apps.catalog.services import create_listing, normalize_isbn
from apps.catalog.signals import listing_published
from apps.catalog.validators import validate_image

from .factories import make_book, make_listing

BOOK_DATA = {"title": "測試書", "author": "測試作者", "publisher": "測試出版社", "edition": "", "category": "other"}
LISTING_DATA = {"condition_note": "書況良好", "price": 300}


def image_bytes(fmt="PNG", size=(10, 10)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, format=fmt)
    return buffer.getvalue()


def upload(name, content=None):
    return SimpleUploadedFile(name, content or image_bytes(), content_type="image/png")


class MediaTestCase(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        settings = override_settings(MEDIA_ROOT=self.media.name)
        settings.enable()
        self.addCleanup(settings.disable)

    def stored_files(self):
        return [p for p in Path(self.media.name).rglob("*") if p.is_file()]


class UploadSafetyTests(MediaTestCase):
    """上傳的圖片不能以上傳者給的檔名存檔：內容是圖片、檔名是 .html 的檔案會被當成網頁（stored XSS）。"""

    def test_image_with_html_extension_is_rejected(self):
        polyglot = image_bytes() + b"<script>alert(1)</script>"
        for name in ["evil.html", "evil.svg", "evil.js", "no-extension"]:
            with self.subTest(name=name):
                with self.assertRaises(ValidationError):
                    validate_image(upload(name, polyglot))

    def test_stored_file_names_are_generated_by_the_server(self):
        listing = create_listing(make_user(), "9780000001001", BOOK_DATA, LISTING_DATA, [upload("我的 照片.PNG")])
        name = listing.photos.get().image.name
        self.assertRegex(name, r"^listings/[0-9a-f]{32}\.png$")

    def test_files_are_deleted_when_listing_creation_rolls_back(self):
        def broken_receiver(**kwargs):
            raise RuntimeError("通知失敗")

        listing_published.connect(broken_receiver)
        self.addCleanup(listing_published.disconnect, broken_receiver)
        with self.assertRaises(RuntimeError):
            create_listing(make_user(), "9780000001002", BOOK_DATA, LISTING_DATA, [upload("a.png"), upload("b.png")])
        self.assertFalse(Listing.objects.exists())
        self.assertEqual(self.stored_files(), [])

    def test_decompression_bomb_is_a_validation_error(self):
        with mock.patch.object(Image, "MAX_IMAGE_PIXELS", 10):
            with self.assertRaises(ValidationError):
                validate_image(upload("big.png", image_bytes(size=(50, 50))))

    def test_phone_camera_mpo_jpeg_is_accepted(self):
        buffer = io.BytesIO()
        first, second = Image.new("RGB", (10, 10), "white"), Image.new("RGB", (10, 10), "black")
        first.save(buffer, format="MPO", save_all=True, append_images=[second])
        validate_image(SimpleUploadedFile("photo.jpg", buffer.getvalue(), content_type="image/jpeg"))


class IsbnAndInputTests(MediaTestCase):
    def test_full_width_digits_map_to_the_same_book(self):
        self.assertEqual(normalize_isbn("９７８０００００００１０１"), "9780000000101")
        book = make_book(isbn="9780000000101")
        listing = create_listing(make_user(), "９７８０００００００１０１", BOOK_DATA, LISTING_DATA, [upload("a.png")])
        self.assertEqual(listing.book, book)
        self.assertEqual(Book.objects.count(), 1)

    def test_listing_data_cannot_set_status_or_seller(self):
        seller = make_user()
        data = {**LISTING_DATA, "status": Listing.Status.SOLD, "seller": make_user()}
        listing = create_listing(seller, "9780000001003", BOOK_DATA, data, [upload("a.png")])
        self.assertEqual(listing.status, Listing.Status.ACTIVE)
        self.assertEqual(listing.seller, seller)

    def test_unreasonable_price_and_note_are_rejected(self):
        for data in [{**LISTING_DATA, "price": 10_000_000}, {**LISTING_DATA, "condition_note": "字" * 3000}]:
            with self.subTest(data=list(data)):
                with self.assertRaises(ValidationError):
                    create_listing(make_user(), "9780000001004", BOOK_DATA, data, [upload("a.png")])
        self.assertFalse(Listing.objects.exists())

    def test_clearing_a_missing_cover_does_not_crash(self):
        seller = make_user()
        self.client.force_login(seller)
        response = self.client.post(
            reverse("catalog:listing_create"),
            {"isbn": "9780000001005", **BOOK_DATA, "cover-clear": "on", **LISTING_DATA, "photos": [upload("a.png")]},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Book.objects.get(isbn="9780000001005").cover)

    def test_very_long_search_text_does_not_crash(self):
        response = self.client.get(reverse("catalog:home"), {"q": "書" * 60000})
        self.assertEqual(response.status_code, 200)

    def test_book_page_accepts_hyphenated_isbn(self):
        make_book(isbn="9780000000118")
        self.assertEqual(self.client.get("/books/978-0-00-000011-8/").status_code, 200)


class WithdrawnListingTests(TestCase):
    """已下架的刊登只有賣家看得到（OP-09、OP-25）。"""

    def test_only_the_seller_can_open_a_withdrawn_listing(self):
        listing = make_listing(status=Listing.Status.WITHDRAWN)
        url = reverse("catalog:listing_detail", args=[listing.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(listing.seller)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_reserved_and_sold_listings_stay_visible(self):
        for status in [Listing.Status.RESERVED, Listing.Status.SOLD]:
            with self.subTest(status=status):
                listing = make_listing(status=status)
                self.assertEqual(self.client.get(reverse("catalog:listing_detail", args=[listing.pk])).status_code, 200)
