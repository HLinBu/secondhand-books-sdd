import shutil
import tempfile

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.catalog.models import Book, Listing, ListingPhoto
from apps.catalog.services import create_listing
from apps.catalog.signals import listing_published

from .factories import make_book, make_user
from .test_validators import make_image

# 上傳的照片寫到暫存資料夾，不寫進專案的 media/
TEMP_MEDIA = tempfile.mkdtemp()


def tearDownModule():
    shutil.rmtree(TEMP_MEDIA, ignore_errors=True)


def photos(count):
    return [make_image("PNG", f"photo{number}.png") for number in range(count)]


BOOK_DATA = {
    "title": "演算法筆記",
    "author": "陳小華",
    "publisher": "範例出版社",
    "edition": "二版",
    "category": Book.Category.COMPUTING,
}
LISTING_DATA = {"condition_note": "封面有摺痕，內頁無劃記", "price": 250}


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class CreateListingServiceTests(TestCase):
    """OP-07：建立刊登（FR-006 至 FR-010、AI-01、AI-11、V-04）。"""

    def setUp(self):
        self.seller = make_user()

    def assert_nothing_created(self):
        self.assertEqual(Listing.objects.count(), 0)
        self.assertEqual(Book.objects.count(), 0)
        self.assertEqual(ListingPhoto.objects.count(), 0)

    def test_creates_active_listing_with_new_book_and_photos(self):
        listing = create_listing(self.seller, "9780000088001", BOOK_DATA, LISTING_DATA, photos(2))

        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.ACTIVE)
        self.assertEqual(listing.seller, self.seller)
        self.assertEqual(listing.price, 250)
        self.assertEqual(listing.condition_note, "封面有摺痕，內頁無劃記")
        self.assertEqual(listing.photos.count(), 2)
        book = Book.objects.get(isbn="9780000088001")
        self.assertEqual(listing.book, book)
        self.assertEqual(book.title, "演算法筆記")
        self.assertEqual(book.category, Book.Category.COMPUTING)

    def test_unverified_seller_is_rejected(self):
        unverified = make_user(email_verified=False)

        with self.assertRaises(PermissionDenied):
            create_listing(unverified, "9780000088002", BOOK_DATA, LISTING_DATA, photos(1))

        self.assert_nothing_created()

    def test_zero_or_six_photos_are_rejected(self):
        for count in [0, 6]:
            with self.subTest(count=count):
                with self.assertRaises(ValidationError):
                    create_listing(self.seller, "9780000088003", BOOK_DATA, LISTING_DATA, photos(count))
                self.assert_nothing_created()

    def test_one_and_five_photos_are_accepted(self):
        for count in [1, 5]:
            with self.subTest(count=count):
                listing = create_listing(self.seller, "9780000088004", BOOK_DATA, LISTING_DATA, photos(count))
                self.assertEqual(listing.photos.count(), count)

    def test_photo_that_is_not_an_image_is_rejected(self):
        fake = SimpleUploadedFile("fake.jpg", b"not an image", content_type="image/jpeg")

        with self.assertRaises(ValidationError):
            create_listing(self.seller, "9780000088005", BOOK_DATA, LISTING_DATA, [fake])

        self.assert_nothing_created()

    def test_price_below_one_is_rejected(self):
        with self.assertRaises(ValidationError):
            create_listing(self.seller, "9780000088006", BOOK_DATA, {**LISTING_DATA, "price": 0}, photos(1))

        self.assert_nothing_created()

    def test_existing_isbn_shares_the_same_book(self):
        book = make_book(isbn="9780000088007", title="原本的書名")
        first = create_listing(make_user(), book.isbn, {}, LISTING_DATA, photos(1))

        # 第二位賣家就算填了不同的書目資料，也沿用既有書目（AI-02）
        second = create_listing(self.seller, book.isbn, BOOK_DATA, LISTING_DATA, photos(1))

        self.assertEqual(Book.objects.count(), 1)
        self.assertEqual(first.book, book)
        self.assertEqual(second.book, book)
        book.refresh_from_db()
        self.assertEqual(book.title, "原本的書名")
        self.assertEqual(book.listings.count(), 2)

    def test_sends_listing_published_signal(self):
        received = []

        def receiver(sender, listing, **kwargs):
            received.append(listing)

        listing_published.connect(receiver)
        self.addCleanup(listing_published.disconnect, receiver)

        listing = create_listing(self.seller, "9780000088008", BOOK_DATA, LISTING_DATA, photos(1))

        self.assertEqual(received, [listing])

    def test_rejected_listing_sends_no_signal(self):
        received = []

        def receiver(sender, listing, **kwargs):
            received.append(listing)

        listing_published.connect(receiver)
        self.addCleanup(listing_published.disconnect, receiver)

        with self.assertRaises(ValidationError):
            create_listing(self.seller, "9780000088009", BOOK_DATA, LISTING_DATA, photos(0))

        self.assertEqual(received, [])

    def test_failing_receiver_rolls_back_the_listing(self):
        """訊號在交易內送出：通知建立失敗時，刊登也不成立（design review #9 的決定）。"""

        def broken_receiver(sender, listing, **kwargs):
            raise RuntimeError("receiver 壞了")

        listing_published.connect(broken_receiver)
        self.addCleanup(listing_published.disconnect, broken_receiver)

        with self.assertRaises(RuntimeError):
            create_listing(self.seller, "9780000088010", BOOK_DATA, LISTING_DATA, photos(1))

        self.assert_nothing_created()


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class CreateListingPageTests(TestCase):
    """OP-07 的頁面：/listings/new/（已驗證才可使用）。"""

    def setUp(self):
        self.url = reverse("catalog:listing_create")
        self.seller = make_user()

    def form_data(self, **overrides):
        data = {"isbn": "9780000077001", **BOOK_DATA, **LISTING_DATA, "photos": photos(1)}
        data.update(overrides)
        return data

    def assert_rejected(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Listing.objects.count(), 0)
        self.assertEqual(Book.objects.count(), 0)

    def test_seller_creates_listing(self):
        self.client.force_login(self.seller)

        response = self.client.post(self.url, self.form_data(photos=photos(3)), follow=True)

        listing = Listing.objects.get()
        self.assertRedirects(response, reverse("catalog:listing_detail", args=[listing.pk]))
        self.assertContains(response, "刊登已上架")
        self.assertEqual(listing.seller, self.seller)
        self.assertEqual(listing.status, Listing.Status.ACTIVE)
        self.assertEqual(listing.book.isbn, "9780000077001")
        self.assertEqual(listing.book.title, "演算法筆記")
        self.assertEqual(listing.photos.count(), 3)

    def test_isbn_with_hyphens_is_stored_without_them(self):
        self.client.force_login(self.seller)

        self.client.post(self.url, self.form_data(isbn="978-0-0000-7700-2"))

        self.assertEqual(Listing.objects.get().book.isbn, "9780000077002")

    def test_existing_isbn_needs_no_book_fields_and_shares_the_book(self):
        book = make_book(isbn="9780000077003")
        self.client.force_login(self.seller)

        response = self.client.post(self.url, {"isbn": book.isbn, **LISTING_DATA, "photos": photos(1)})

        listing = Listing.objects.get()
        self.assertRedirects(response, reverse("catalog:listing_detail", args=[listing.pk]))
        self.assertEqual(listing.book, book)
        self.assertEqual(Book.objects.count(), 1)

    def test_anonymous_visitor_is_sent_to_login(self):
        response = self.client.post(self.url, self.form_data())

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])
        self.assertEqual(Listing.objects.count(), 0)

    def test_unverified_user_is_rejected(self):
        self.client.force_login(make_user(email_verified=False))

        response = self.client.post(self.url, self.form_data(), follow=True)

        self.assertContains(response, "請先完成 Email 驗證")
        self.assertEqual(Listing.objects.count(), 0)
        self.assertEqual(Book.objects.count(), 0)

    def test_no_photo_is_rejected(self):
        self.client.force_login(self.seller)
        data = self.form_data()
        del data["photos"]

        response = self.client.post(self.url, data)

        self.assert_rejected(response)
        self.assertContains(response, "照片需要 1 到 5 張")

    def test_six_photos_are_rejected(self):
        self.client.force_login(self.seller)

        response = self.client.post(self.url, self.form_data(photos=photos(6)))

        self.assert_rejected(response)
        self.assertContains(response, "照片需要 1 到 5 張")

    def test_file_that_is_not_an_allowed_image_is_rejected(self):
        self.client.force_login(self.seller)
        uploads = {
            "文字檔改名": SimpleUploadedFile("fake.jpg", b"not an image", content_type="image/jpeg"),
            "GIF": make_image("GIF", "a.gif"),
        }
        for name, upload in uploads.items():
            with self.subTest(name=name):
                response = self.client.post(self.url, self.form_data(photos=[upload]))
                self.assert_rejected(response)
                self.assertTrue(response.context["listing_form"].errors["photos"])

    def test_price_must_be_an_integer_of_at_least_one(self):
        self.client.force_login(self.seller)
        for price in ["0", "-5", "12.5", "abc", ""]:
            with self.subTest(price=price):
                response = self.client.post(self.url, self.form_data(price=price))
                self.assert_rejected(response)
                self.assertTrue(response.context["listing_form"].errors["price"])

    def test_new_book_needs_book_fields(self):
        self.client.force_login(self.seller)

        response = self.client.post(self.url, self.form_data(title=""))

        self.assert_rejected(response)
        self.assertTrue(response.context["book_form"].errors["title"])
