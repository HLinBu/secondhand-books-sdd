"""T096：展示用假資料指令 seed_demo_data。

密碼不寫在程式碼裡：測試每次產生一組隨機密碼。上傳的照片寫到暫存資料夾，不寫進專案的 media/。
"""

import os
import secrets
import shutil
import tempfile
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from apps.accounts.tests.factories import make_user
from apps.backoffice.management.commands.seed_demo_data import DEMO_BOOKS, DEMO_USERS
from apps.catalog.models import Book, Listing, ListingPhoto
from apps.catalog.services import clean_isbn

User = get_user_model()

TEMP_MEDIA = tempfile.mkdtemp()


def tearDownModule():
    shutil.rmtree(TEMP_MEDIA, ignore_errors=True)


def isbn13_is_valid(isbn):
    digits = [int(d) for d in isbn]
    return len(digits) == 13 and sum(d * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits)) % 10 == 0


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class SeedDemoDataTests(TestCase):
    def setUp(self):
        self.password = secrets.token_urlsafe(16)
        # 測試不受開發者本機的 DEMO_PASSWORD 影響
        environ = mock.patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop("DEMO_PASSWORD", None)

    def seed(self, *args, **options):
        out, err = StringIO(), StringIO()
        call_command("seed_demo_data", *args, stdout=out, stderr=err, **options)
        return out.getvalue() + err.getvalue()

    def test_creates_three_verified_members(self):
        self.seed(password=self.password)

        for email, nickname in [
            ("buyer-a@example.com", "測試買家A"),
            ("seller-b@example.com", "測試賣家B"),
            ("buyer-c@example.com", "測試買家C"),
        ]:
            with self.subTest(email=email):
                user = User.objects.get(email=email)
                self.assertEqual(user.nickname, nickname)
                self.assertTrue(user.email_verified)
                self.assertTrue(user.is_active)
                self.assertEqual(user.role, User.Role.MEMBER)
                self.assertTrue(user.check_password(self.password))

    def test_creates_active_listings_by_seller_b_through_the_service(self):
        self.seed(password=self.password)

        seller = User.objects.get(email="seller-b@example.com")
        listings = Listing.objects.filter(seller=seller)
        self.assertEqual(listings.count(), len(DEMO_BOOKS))
        self.assertGreaterEqual(listings.count(), 3)
        for listing in listings:
            with self.subTest(isbn=listing.book.isbn):
                self.assertEqual(listing.status, Listing.Status.ACTIVE)
                self.assertGreaterEqual(listing.price, 1)
                self.assertTrue(1 <= listing.photos.count() <= 5)

    def test_book_isbns_pass_validation_and_have_valid_check_digits(self):
        self.seed(password=self.password)

        self.assertEqual(Book.objects.count(), len(DEMO_BOOKS))
        for book in Book.objects.all():
            with self.subTest(isbn=book.isbn):
                self.assertEqual(clean_isbn(book.isbn), book.isbn)
                self.assertTrue(isbn13_is_valid(book.isbn))

    def test_running_twice_does_not_duplicate_anything(self):
        self.seed(password=self.password)
        counts = (User.objects.count(), Book.objects.count(), Listing.objects.count(), ListingPhoto.objects.count())

        output = self.seed(password=secrets.token_urlsafe(16))

        self.assertEqual(
            (User.objects.count(), Book.objects.count(), Listing.objects.count(), ListingPhoto.objects.count()),
            counts,
        )
        self.assertIn("略過", output)
        # 第二次執行不會改掉既有帳號的密碼
        self.assertTrue(User.objects.get(email="buyer-a@example.com").check_password(self.password))

    def test_reads_password_from_environment_variable(self):
        os.environ["DEMO_PASSWORD"] = self.password
        self.seed()
        self.assertTrue(User.objects.get(email="seller-b@example.com").check_password(self.password))

    def test_refuses_without_password(self):
        with self.assertRaisesMessage(CommandError, "DEMO_PASSWORD"):
            self.seed()
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(Listing.objects.count(), 0)

    def test_refuses_weak_password(self):
        with self.assertRaises(CommandError):
            self.seed(password="123")
        self.assertEqual(User.objects.count(), 0)

    def test_does_not_print_the_password(self):
        output = self.seed(password=self.password)
        self.assertNotIn(self.password, output)
        self.assertIn("seller-b@example.com", output)

        os.environ["DEMO_PASSWORD"] = self.password
        output = self.seed()
        self.assertNotIn(self.password, output)

    def test_uses_example_com_addresses_only(self):
        self.seed(password=self.password)
        self.assertTrue(all(email.endswith("@example.com") for _, email, _ in DEMO_USERS))
        self.assertTrue(all(user.email.endswith("@example.com") for user in User.objects.all()))

    def test_refuses_when_existing_seller_cannot_trade(self):
        make_user(email="seller-b@example.com", nickname="測試賣家B", email_verified=False)
        with self.assertRaisesMessage(CommandError, "seller-b@example.com"):
            self.seed(password=self.password)
        self.assertEqual(Listing.objects.count(), 0)
