"""US8 的頁面：刊登的訊息（pages.md `/listings/<id>/messages/`）與刊登詳情上的訊息連結。

商業規則已在 test_messages.py 測過；這裡測頁面有沒有接對 service，以及誰看得到什麼。
"""

from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse

from apps.accounts.tests.factories import make_user
from apps.catalog.models import Listing
from apps.catalog.tests.factories import make_listing
from apps.messaging.models import Message

from .factories import make_message

LOGIN_URL = "/accounts/login/"


def thread_url(listing):
    return reverse("messaging:listing_messages", args=[listing.pk])


class MessagePageTestCase(TestCase):
    def setUp(self):
        self.seller = make_user(nickname="測試賣家")
        self.buyer = make_user(nickname="測試買家")
        self.listing = make_listing(seller=self.seller)
        self.url = thread_url(self.listing)

    def assertLoginRequired(self, response):
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(LOGIN_URL), response.url)


class AnonymousTests(MessagePageTestCase):
    def test_get_redirects_to_login(self):
        self.assertLoginRequired(self.client.get(self.url))

    def test_post_redirects_to_login_and_sends_nothing(self):
        response = self.client.post(self.url, {"content": "請問有劃線嗎？"})
        self.assertLoginRequired(response)
        self.assertFalse(Message.objects.exists())


class BuyerPageTests(MessagePageTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.buyer)

    def test_empty_thread_shows_empty_state_and_form(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "messaging/thread.html")
        self.assertContains(response, "還沒有訊息")
        self.assertContains(response, 'name="content"')
        self.assertContains(response, "測試賣家")

    def test_post_sends_to_seller_and_redirects_back(self):
        response = self.client.post(self.url, {"content": "請問有劃線嗎？"})

        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        message = Message.objects.get()
        self.assertEqual((message.sender, message.recipient, message.listing), (self.buyer, self.seller, self.listing))
        self.assertIn("訊息已送出。", [str(m) for m in get_messages(response.wsgi_request)])
        self.assertContains(self.client.get(self.url), "請問有劃線嗎？")

    def test_posted_recipient_is_ignored_for_non_sellers(self):
        other = make_user()
        self.client.post(self.url, {"content": "請問有劃線嗎？", "recipient": other.pk})
        self.assertEqual(Message.objects.get().recipient, self.seller)

    def test_empty_content_shows_error_and_sends_nothing(self):
        response = self.client.post(self.url, {"content": "   "})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "請輸入訊息內容")
        self.assertFalse(Message.objects.exists())

    def test_too_long_content_is_rejected(self):
        response = self.client.post(self.url, {"content": "字" * 1001})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Message.objects.exists())

    def test_does_not_see_other_buyers_messages(self):
        other = make_user(nickname="另一位買家")
        make_message(self.listing, other, self.seller, content="別人的秘密問題")
        make_message(self.listing, self.buyer, self.seller, content="我的問題")

        response = self.client.get(self.url)
        self.assertContains(response, "我的問題")
        self.assertNotContains(response, "別人的秘密問題")
        self.assertNotContains(response, "另一位買家")

    def test_unknown_listing_is_404(self):
        self.assertEqual(self.client.get(reverse("messaging:listing_messages", args=[999999])).status_code, 404)

    def test_sold_listing_still_allows_messages(self):
        listing = make_listing(seller=self.seller, status=Listing.Status.SOLD)
        response = self.client.post(thread_url(listing), {"content": "請問什麼時候出貨？"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Message.objects.filter(listing=listing).exists())

    def test_withdrawn_listing_is_404_without_history(self):
        listing = make_listing(seller=self.seller, status=Listing.Status.WITHDRAWN)
        self.assertEqual(self.client.get(thread_url(listing)).status_code, 404)
        self.assertEqual(self.client.post(thread_url(listing), {"content": "還賣嗎？"}).status_code, 404)
        self.assertFalse(Message.objects.exists())

    def test_withdrawn_listing_keeps_history_for_the_asker(self):
        make_message(self.listing, self.buyer, self.seller, content="我的問題")
        Listing.objects.filter(pk=self.listing.pk).update(status=Listing.Status.WITHDRAWN)

        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "我的問題")

    def test_deleted_seller_shows_label_and_no_form(self):
        make_message(self.listing, self.buyer, self.seller, content="我的問題")
        self.seller.delete()

        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "已刪除的使用者")
        self.assertNotContains(response, 'name="content"')

        response = self.client.post(self.url, {"content": "還在嗎？"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Message.objects.count(), 1)


class SellerPageTests(MessagePageTestCase):
    def setUp(self):
        super().setUp()
        self.other_buyer = make_user(nickname="第二位買家")
        make_message(self.listing, self.buyer, self.seller, content="買家的問題")
        make_message(self.listing, self.other_buyer, self.seller, content="第二位的問題")
        self.client.force_login(self.seller)

    def test_seller_sees_conversations_grouped_by_asker(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        # US8 情境 1：賣家看得到訊息屬於哪一筆刊登
        self.assertContains(response, self.listing.book.title)
        self.assertContains(response, "買家的問題")
        self.assertContains(response, "第二位的問題")
        self.assertContains(response, "測試買家")
        self.assertContains(response, "第二位買家")
        conversations = response.context["conversations"]
        self.assertEqual({c["counterpart"] for c in conversations}, {self.buyer, self.other_buyer})
        self.assertContains(response, f'name="recipient" value="{self.buyer.pk}"')
        self.assertContains(response, f'name="recipient" value="{self.other_buyer.pk}"')

    def test_seller_replies_to_chosen_asker(self):
        response = self.client.post(self.url, {"content": "沒有劃線。", "recipient": self.buyer.pk})

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(self.url))
        reply = Message.objects.get(sender=self.seller)
        self.assertEqual(reply.recipient, self.buyer)

        # 回覆只有那位買家看得到
        self.client.force_login(self.other_buyer)
        self.assertNotContains(self.client.get(self.url), "沒有劃線。")
        self.client.force_login(self.buyer)
        self.assertContains(self.client.get(self.url), "沒有劃線。")

    def test_seller_cannot_reply_to_someone_who_never_asked(self):
        stranger = make_user()
        response = self.client.post(self.url, {"content": "要不要買？", "recipient": stranger.pk})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "只能回覆曾在這筆刊登提問的使用者")
        self.assertFalse(Message.objects.filter(sender=self.seller).exists())

    def test_seller_must_choose_recipient(self):
        response = self.client.post(self.url, {"content": "大家好"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Message.objects.filter(sender=self.seller).exists())

    def test_seller_cannot_message_themself(self):
        response = self.client.post(self.url, {"content": "自言自語", "recipient": self.seller.pk})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Message.objects.filter(sender=self.seller).exists())

    def test_deleted_asker_shows_label_without_reply_form(self):
        self.other_buyer.delete()
        response = self.client.get(self.url)
        self.assertContains(response, "已刪除的使用者")
        self.assertContains(response, "第二位的問題")
        # 只剩一位可以回覆的買家
        self.assertContains(response, 'name="recipient"', count=1)

    def test_empty_state_without_questions(self):
        listing = make_listing(seller=self.seller)
        response = self.client.get(thread_url(listing))
        self.assertContains(response, "還沒有買家提問")
        self.assertNotContains(response, 'name="content"')

    def test_seller_can_open_withdrawn_listing(self):
        listing = make_listing(seller=self.seller, status=Listing.Status.WITHDRAWN)
        self.assertEqual(self.client.get(thread_url(listing)).status_code, 200)


class ListingDetailLinkTests(MessagePageTestCase):
    def detail(self, listing=None):
        return self.client.get(reverse("catalog:listing_detail", args=[(listing or self.listing).pk]))

    def test_anonymous_sees_login_link_back_to_messages(self):
        response = self.detail()
        self.assertContains(response, f"{LOGIN_URL}?next={self.url}")
        self.assertContains(response, "登入後傳訊息給賣家")

    def test_buyer_sees_message_seller_link(self):
        self.client.force_login(self.buyer)
        response = self.detail()
        self.assertContains(response, f'href="{self.url}"')
        self.assertContains(response, "傳訊息給賣家")

    def test_seller_sees_questions_link_with_count(self):
        make_message(self.listing, self.buyer, self.seller)
        make_message(self.listing, self.buyer, self.seller)
        make_message(self.listing, make_user(), self.seller)
        self.client.force_login(self.seller)
        response = self.detail()
        self.assertContains(response, f'href="{self.url}"')
        self.assertContains(response, "查看買家的提問")
        self.assertContains(response, "2 位")
        self.assertNotContains(response, "傳訊息給賣家")

    def test_no_link_when_seller_is_deleted(self):
        self.client.force_login(self.buyer)
        self.seller.delete()
        response = self.detail()
        self.assertNotContains(response, self.url)
        self.assertNotContains(response, "傳訊息給賣家")
