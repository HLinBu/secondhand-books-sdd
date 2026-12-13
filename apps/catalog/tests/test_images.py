"""上傳的圖片存檔前會去掉 EXIF（含 GPS）並縮小過大的圖片（images.py）。"""

import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from apps.accounts.tests.factories import make_user
from apps.catalog.images import MAX_SIDE, sanitize_image
from apps.catalog.services import create_listing

TEMP_MEDIA = tempfile.mkdtemp()

GPS_IFD = 0x8825


def tearDownModule():
    shutil.rmtree(TEMP_MEDIA, ignore_errors=True)


def jpeg_with_gps(size=(400, 300), name="photo.jpg"):
    image = Image.new("RGB", size, (200, 30, 30))
    exif = Image.Exif()
    exif[0x010F] = "TestCamera"  # Make
    exif.get_ifd(GPS_IFD).update({1: "N", 2: (25.0, 2.0, 0.0), 3: "E", 4: (121.0, 33.0, 0.0)})
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", exif=exif)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


class SanitizeImageTests(TestCase):
    def test_exif_and_gps_are_removed(self):
        upload = jpeg_with_gps()
        with Image.open(upload) as before:
            self.assertTrue(before.getexif().get_ifd(GPS_IFD))
        cleaned = sanitize_image(upload)
        with Image.open(cleaned) as after:
            self.assertEqual(after.format, "JPEG")
            self.assertEqual(dict(after.getexif()), {})
            self.assertNotIn("exif", after.info)

    def test_large_images_are_scaled_down(self):
        cleaned = sanitize_image(jpeg_with_gps(size=(4000, 3000)))
        with Image.open(cleaned) as after:
            self.assertEqual(max(after.size), MAX_SIDE)

    def test_png_and_webp_keep_their_format(self):
        for image_format, extension in [("PNG", ".png"), ("WEBP", ".webp")]:
            with self.subTest(image_format=image_format):
                buffer = io.BytesIO()
                Image.new("RGBA", (50, 50), (0, 0, 255, 128)).save(buffer, image_format)
                cleaned = sanitize_image(SimpleUploadedFile(f"x{extension}", buffer.getvalue()))
                self.assertTrue(cleaned.name.endswith(extension))
                with Image.open(cleaned) as after:
                    self.assertEqual(after.format, image_format)


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class ListingPhotosAreSanitizedTests(TestCase):
    def test_saved_listing_photo_has_no_gps(self):
        seller = make_user()
        listing = create_listing(
            seller,
            "9780000991010",
            {"title": "測試", "author": "測試作者", "publisher": "測試出版社", "category": "other"},
            {"condition_note": "書況良好", "price": 100},
            [jpeg_with_gps()],
        )
        with listing.photos.get().image.open("rb") as stored, Image.open(stored) as image:
            self.assertEqual(dict(image.getexif()), {})
