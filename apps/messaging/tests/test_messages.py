"""US8 的商業規則：針對刊登傳訊息（OP-28、FR-031）與誰看得到訊息。

頁面在 test_message_pages.py 測；這裡直接呼叫 services。
"""

import datetime

from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from apps.accounts.tests.factories import make_user
from apps.catalog.models import Listing
from apps.catalog.tests.factories import make_listing
from apps.messaging import services
from apps.messaging.models import MAX_CONTENT_LENGTH, Message

from .factories import NOW, make_message


class SendMessageTests(TestCase):
    def setUp(self):
        self.seller = make_user()
        self.buyer = make_user()
        self.listing = make_listing(seller=self.seller)

    def test_buyer_sends_to_seller_and_all_fields_are_recorded(self):
        message = services.send_message(self.buyer, self.listing, "  請問有劃線嗎？  ", now=NOW)

        message.refresh_from_db()
        self.assertEqual(message.listing, self.listing)
        self.assertEqual(message.sender, self.buyer)
        self.assertEqual(message.recipient, self.seller)
        self.assertEqual(message.content, "請問有劃線嗎？")
        self.assertEqual(message.created_at, NOW)

    def test_time_defaults_to_now(self):
        message = services.send_message(self.buyer, self.listing, "請問有劃線嗎？")
        self.assertIsNotNone(message.created_at)

    def test_seller_replies_to_the_asker(self):
        services.send_message(self.buyer, self.listing, "請問有劃線嗎？", now=NOW)

        reply = services.send_message(
            self.seller, self.listing, "沒有劃線。", recipient=self.buyer, now=NOW + datetime.timedelta(minutes=5)
        )

        self.assertEqual(reply.sender, self.seller)
        self.assertEqual(reply.recipient, self.buyer)
        self.assertEqual(reply.listing, self.listing)

    def test_seller_must_choose_a_recipient(self):
        services.send_message(self.buyer, self.listing, "請問有劃線嗎？")
        with self.assertRaises(ValidationError):
            services.send_message(self.seller, self.listing, "沒有劃線。")

    def test_seller_cannot_message_someone_who_never_asked(self):
        stranger = make_user()
        with self.assertRaises(ValidationError):
            services.send_message(self.seller, self.listing, "要不要買？", recipient=stranger)
        self.assertFalse(Message.objects.exists())

    def test_asking_on_another_listing_does_not_count(self):
        other_listing = make_listing(seller=self.seller)
        services.send_message(self.buyer, other_listing, "請問有劃線嗎？")
        with self.assertRaises(ValidationError):
            services.send_message(self.seller, self.listing, "沒有劃線。", recipient=self.buyer)

    def test_seller_cannot_message_themself(self):
        with self.assertRaises(ValidationError):
            services.send_message(self.seller, self.listing, "自言自語", recipient=self.seller)
        self.assertFalse(Message.objects.exists())

    def test_non_seller_always_sends_to_the_seller(self):
        other_buyer = make_user()
        services.send_message(other_buyer, self.listing, "請問還在嗎？")
        with self.assertRaises(ValidationError):
            services.send_message(self.buyer, self.listing, "你好", recipient=other_buyer)

    def test_anonymous_user_is_rejected(self):
        with self.assertRaises(PermissionDenied):
            services.send_message(AnonymousUser(), self.listing, "請問有劃線嗎？")
        with self.assertRaises(PermissionDenied):
            services.send_message(None, self.listing, "請問有劃線嗎？")
        self.assertFalse(Message.objects.exists())

    def test_suspended_user_is_rejected(self):
        self.buyer.is_active = False
        self.buyer.save()
        with self.assertRaises(PermissionDenied):
            services.send_message(self.buyer, self.listing, "請問有劃線嗎？")

    def test_unverified_user_can_ask(self):
        # OP-28 的前置條件只有「已登入」，不要求 Email 驗證
        unverified = make_user(email_verified=False)
        message = services.send_message(unverified, self.listing, "請問有劃線嗎？")
        self.assertEqual(message.recipient, self.seller)

    def test_empty_content_is_rejected(self):
        for content in ("", "   ", "\n\t"):
            with self.subTest(content=content), self.assertRaises(ValidationError):
                services.send_message(self.buyer, self.listing, content)
        self.assertFalse(Message.objects.exists())

    def test_content_length_limit(self):
        services.send_message(self.buyer, self.listing, "字" * MAX_CONTENT_LENGTH)
        with self.assertRaises(ValidationError):
            services.send_message(self.buyer, self.listing, "字" * (MAX_CONTENT_LENGTH + 1))
        self.assertEqual(Message.objects.count(), 1)

    def test_cannot_message_a_deleted_seller(self):
        self.seller.delete()
        self.listing.refresh_from_db()
        with self.assertRaises(ValidationError):
            services.send_message(self.buyer, self.listing, "請問還在嗎？")

    def test_cannot_reply_to_a_deleted_asker(self):
        services.send_message(self.buyer, self.listing, "請問有劃線嗎？")
        self.buyer.delete()
        with self.assertRaises(ValidationError):
            services.send_message(self.seller, self.listing, "沒有劃線。", recipient=None)

    def test_reserved_and_sold_listings_still_allow_messages(self):
        # 下單後買賣雙方仍可能需要聯絡
        for status in (Listing.Status.RESERVED, Listing.Status.SOLD):
            with self.subTest(status=status):
                listing = make_listing(seller=self.seller, status=status)
                services.send_message(self.buyer, listing, "請問什麼時候出貨？")
                services.send_message(self.seller, listing, "明天出貨。", recipient=self.buyer)

    def test_withdrawn_listing_rejects_new_askers(self):
        listing = make_listing(seller=self.seller, status=Listing.Status.WITHDRAWN)
        with self.assertRaises(ValidationError):
            services.send_message(self.buyer, listing, "請問還賣嗎？")

    def test_withdrawn_listing_keeps_existing_conversations(self):
        services.send_message(self.buyer, self.listing, "請問有劃線嗎？")
        self.listing.status = Listing.Status.WITHDRAWN
        self.listing.save()

        services.send_message(self.seller, self.listing, "已經下架了，抱歉。", recipient=self.buyer)
        services.send_message(self.buyer, self.listing, "好的，謝謝。")
        self.assertEqual(Message.objects.filter(listing=self.listing).count(), 3)


class DeletedUserTests(TestCase):
    def test_messages_are_kept_when_an_account_is_deleted(self):
        # Q-02：保留紀錄，使用者欄位設為空
        seller, buyer = make_user(), make_user()
        listing = make_listing(seller=seller)
        make_message(listing, buyer, seller)
        make_message(listing, seller, buyer, content="沒有劃線。")

        buyer.delete()

        self.assertEqual(Message.objects.count(), 2)
        self.assertEqual(Message.objects.filter(sender__isnull=True).count(), 1)
        self.assertEqual(Message.objects.filter(recipient__isnull=True).count(), 1)


class VisibilityTests(TestCase):
    def setUp(self):
        self.seller = make_user()
        self.buyer_a = make_user()
        self.buyer_b = make_user()
        self.listing = make_listing(seller=self.seller)
        self.a_asks = make_message(self.listing, self.buyer_a, self.seller, content="A 的問題")
        self.reply_a = make_message(
            self.listing, self.seller, self.buyer_a, content="回覆 A", created_at=NOW + datetime.timedelta(minutes=1)
        )
        self.b_asks = make_message(
            self.listing, self.buyer_b, self.seller, content="B 的問題", created_at=NOW + datetime.timedelta(minutes=2)
        )
        self.other_listing_message = make_message(make_listing(seller=self.seller), self.buyer_a, self.seller)

    def test_only_sender_and_recipient_can_see_a_message(self):
        self.assertEqual(list(services.messages_visible_to(self.buyer_a, self.listing)), [self.a_asks, self.reply_a])
        self.assertEqual(list(services.messages_visible_to(self.buyer_b, self.listing)), [self.b_asks])
        self.assertEqual(
            list(services.messages_visible_to(self.seller, self.listing)), [self.a_asks, self.reply_a, self.b_asks]
        )

    def test_unrelated_and_anonymous_users_see_nothing(self):
        self.assertFalse(services.messages_visible_to(make_user(), self.listing).exists())
        self.assertFalse(services.messages_visible_to(AnonymousUser(), self.listing).exists())

    def test_messages_for_listing_returns_every_message_of_that_listing_in_time_order(self):
        # 給爭議裁決頁面使用（FR-025）
        self.assertEqual(list(services.messages_for_listing(self.listing)), [self.a_asks, self.reply_a, self.b_asks])
