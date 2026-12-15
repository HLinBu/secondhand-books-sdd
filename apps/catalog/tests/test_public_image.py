import shutil
import tempfile
from pathlib import Path

from django.test import TestCase, override_settings

from apps.catalog.services import create_listing

from .factories import make_user
from .test_create_listing import BOOK_DATA, LISTING_DATA, photos
from .test_validators import make_image

TEMP_MEDIA = tempfile.mkdtemp()


def tearDownModule():
    shutil.rmtree(TEMP_MEDIA, ignore_errors=True)


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class PublicImageTests(TestCase):
    """網頁伺服器沒有送出圖片時，Django 也要能送出公開圖片（測試時 DEBUG 是關閉的，和正式環境一樣）。"""

    def create_listing(self):
        book_data = {**BOOK_DATA, "cover": make_image("PNG", "cover.png")}
        return create_listing(make_user(), "9780000088001", book_data, LISTING_DATA, photos(1))

    def test_listing_photo_and_cover_are_served_without_login(self):
        listing = self.create_listing()
        for image in (listing.photos.get().image, listing.book.cover):
            with self.subTest(image=image.name):
                response = self.client.get(image.url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], "image/png")
                self.assertEqual(response["X-Content-Type-Options"], "nosniff")
                with image.open("rb") as saved:
                    self.assertEqual(b"".join(response.streaming_content), saved.read())
                response.close()

    def test_photo_url_on_the_listing_page_works(self):
        listing = self.create_listing()
        url = listing.photos.get().image.url
        self.assertContains(self.client.get(f"/listings/{listing.pk}/"), url)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        response.close()

    def test_missing_image_is_404(self):
        self.assertEqual(self.client.get(f"/media/listings/{'0' * 32}.jpg").status_code, 404)

    def test_other_files_are_not_served(self):
        name = f"{'a' * 32}.jpg"
        for path in (f"disputes/{name}", f"listings/{'b' * 32}.html", "listings/secret.jpg", "secret.txt"):
            file = Path(TEMP_MEDIA, path)
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"private")
            with self.subTest(path=path):
                self.assertEqual(self.client.get(f"/media/{path}").status_code, 404)
        for path in (f"listings/../disputes/{name}", f"listings/%2e%2e/disputes/{name}", f"listings/{name}%0a"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(f"/media/{path}").status_code, 404)

    def test_post_is_not_allowed(self):
        self.assertEqual(self.client.post(f"/media/listings/{'0' * 32}.jpg").status_code, 405)
