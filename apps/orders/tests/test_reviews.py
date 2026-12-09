import datetime

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from apps.accounts.tests.factories import make_user
from apps.orders.models import Order
from apps.orders.services import average_rating_for, create_review, with_average_rating

from .factories import NOW, make_order, make_review


class AverageRatingTests(TestCase):
    """FR-004：平均評價由擁有 Review 的 orders 計算（HW5 design review #4）。"""

    def test_average_rating_counts_reviews_as_buyer_and_seller(self):
        user = make_user()
        make_review(reviewee=user, stars=5, as_seller=True)
        make_review(reviewee=user, stars=3, as_seller=False)
        self.assertEqual(average_rating_for(user), 4.0)
        self.assertIsNone(average_rating_for(make_user()))

    def test_with_average_rating_annotates_a_queryset_in_one_query(self):
        rated, unrated = make_user(), make_user()
        make_review(reviewee=rated, stars=4)
        make_review(reviewee=rated, stars=5, as_seller=False)
        users = get_user_model().objects.filter(pk__in=[rated.pk, unrated.pk])
        with self.assertNumQueries(1):
            ratings = {user.pk: user.average_rating for user in with_average_rating(users)}
        self.assertEqual(ratings, {rated.pk: 4.5, unrated.pk: None})


class CreateReviewTests(TestCase):
    """OP-21：互評。"""

    def test_buyer_and_seller_review_each_other_once(self):
        order = make_order(status=Order.Status.COMPLETED)
        review = create_review(order, order.buyer, stars=5, content="好", now=NOW)
        self.assertEqual(review.reviewee, order.seller)
        review = create_review(order, order.seller, stars=4, content="好", now=NOW)
        self.assertEqual(review.reviewee, order.buyer)
        with self.assertRaises(ValidationError):
            create_review(order, order.buyer, stars=1, content="再一次", now=NOW)
        self.assertEqual(average_rating_for(order.seller), 5.0)

    def test_stars_must_be_between_1_and_5(self):
        order = make_order(status=Order.Status.COMPLETED)
        for stars in [0, 6]:
            with self.subTest(stars=stars):
                with self.assertRaises(ValidationError):
                    create_review(order, order.buyer, stars=stars, content="", now=NOW)

    def test_review_window_is_14_days_from_completion(self):
        order = make_order(status=Order.Status.COMPLETED, completed_at=NOW)
        last_moment = NOW + datetime.timedelta(days=14) - datetime.timedelta(seconds=1)
        create_review(order, order.buyer, stars=5, content="", now=last_moment)
        with self.assertRaises(ValidationError):
            create_review(order, order.seller, stars=5, content="", now=NOW + datetime.timedelta(days=14))

    def test_only_completed_orders_and_only_participants(self):
        cancelled = make_order(status=Order.Status.CANCELLED)
        with self.assertRaises(ValidationError):
            create_review(cancelled, cancelled.buyer, stars=5, content="", now=NOW)
        completed = make_order(status=Order.Status.COMPLETED)
        with self.assertRaises(PermissionDenied):
            create_review(completed, make_user(), stars=5, content="", now=NOW)
