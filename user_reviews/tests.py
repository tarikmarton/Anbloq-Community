from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from .models import ReviewVote, UserReview


class UserReviewFeatureTests(TestCase):
    review_body = (
        "Anbloq keeps older discussions visible and makes sorting understandable. "
        "The archive works well, while the search could expose more exact filters."
    )

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.alice = User.objects.create_user(username="alice", password="test-pass")
        cls.bob = User.objects.create_user(username="bob", password="test-pass")
        cls.carol = User.objects.create_user(username="carol", password="test-pass")

    def create_review(self, reviewer=None, **kwargs):
        return UserReview.objects.create(
            reviewer=reviewer or self.alice,
            title=kwargs.get("title", "A durable platform with visible history"),
            body=kwargs.get("body", self.review_body),
        )

    def test_reviews_are_available_as_secondary_account_feedback(self):
        response = self.client.get(reverse("user_reviews:index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "User reviews")
        self.assertContains(response, 'aria-current="page"')
        self.assertContains(
            response,
            f'href="{reverse("user_reviews:create")}"',
        )
        self.assertContains(
            response,
            "<span>Give feedback</span>",
            count=1,
            html=True,
        )
        self.assertNotContains(response, "<span>Reviews</span>", html=True)

    def test_page_explains_that_reviews_are_about_anbloq(self):
        response = self.client.get(reverse("user_reviews:index"))

        self.assertContains(response, "Reviews of Anbloq written by its users.")
        self.assertNotContains(response, "Reviewed account")
        self.assertNotContains(response, "exact username")

    def test_create_requires_login(self):
        response = self.client.get(reverse("user_reviews:create"))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('user_reviews:create')}",
        )

    def test_authenticated_user_can_review_anbloq_without_target_user(self):
        self.client.force_login(self.alice)

        response = self.client.post(
            reverse("user_reviews:create"),
            {
                "title": "A durable platform with visible history",
                "body": self.review_body,
                "safety_check": "",
            },
        )

        review = UserReview.objects.get(reviewer=self.alice)
        self.assertRedirects(response, review.get_absolute_url())
        self.assertFalse(review.edited)
        self.assertNotIn("target_username", response.wsgi_request.POST)

    def test_user_with_active_review_is_sent_to_editor(self):
        review = self.create_review()
        self.client.force_login(self.alice)

        response = self.client.get(reverse("user_reviews:create"))

        self.assertRedirects(
            response,
            reverse("user_reviews:edit", kwargs={"pk": review.pk}),
        )

    def test_database_allows_only_one_active_review_per_user(self):
        self.create_review()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_review(title="A second active review")

    def test_user_can_write_again_after_deleting_previous_review(self):
        old_review = self.create_review()
        old_review.deleted = True
        old_review.save(update_fields=["deleted", "updated_at"])

        new_review = self.create_review(title="A new assessment after deletion")

        self.assertNotEqual(old_review.pk, new_review.pk)
        self.assertFalse(new_review.deleted)

    def test_reviewer_can_edit_and_edit_state_is_visible(self):
        review = self.create_review()
        self.client.force_login(self.alice)

        response = self.client.post(
            reverse("user_reviews:edit", kwargs={"pk": review.pk}),
            {
                "title": "A corrected assessment of Anbloq",
                "body": self.review_body + " The revised wording is more precise.",
                "safety_check": "",
            },
        )

        review.refresh_from_db()
        self.assertRedirects(response, review.get_absolute_url())
        self.assertTrue(review.edited)
        self.assertEqual(review.title, "A corrected assessment of Anbloq")

    def test_other_user_cannot_edit_review(self):
        review = self.create_review()
        self.client.force_login(self.carol)

        response = self.client.get(
            reverse("user_reviews:edit", kwargs={"pk": review.pk})
        )

        self.assertEqual(response.status_code, 403)

    def test_reviewer_can_soft_delete_review(self):
        review = self.create_review()
        self.client.force_login(self.alice)

        response = self.client.post(
            reverse("user_reviews:delete", kwargs={"pk": review.pk})
        )

        review.refresh_from_db()
        self.assertRedirects(response, reverse("user_reviews:index"))
        self.assertTrue(review.deleted)
        page = self.client.get(reverse("user_reviews:index"))
        self.assertContains(page, "[deleted by reviewer]")
        self.assertNotContains(page, review.body)

    def test_vote_toggles_and_switches_direction(self):
        review = self.create_review()
        self.client.force_login(self.carol)
        upvote_url = reverse("user_reviews:upvote", kwargs={"pk": review.pk})
        downvote_url = reverse("user_reviews:downvote", kwargs={"pk": review.pk})

        self.client.post(upvote_url)
        vote = ReviewVote.objects.get(review=review, voter=self.carol)
        self.assertEqual(vote.value, ReviewVote.Value.UP)

        self.client.post(downvote_url)
        vote.refresh_from_db()
        self.assertEqual(vote.value, ReviewVote.Value.DOWN)

        self.client.post(downvote_url)
        self.assertFalse(
            ReviewVote.objects.filter(review=review, voter=self.carol).exists()
        )

    def test_reviewer_cannot_vote_on_own_review(self):
        review = self.create_review()
        self.client.force_login(self.alice)

        response = self.client.post(
            reverse("user_reviews:upvote", kwargs={"pk": review.pk})
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(ReviewVote.objects.exists())

    def test_vote_rejects_external_next_url(self):
        review = self.create_review()
        self.client.force_login(self.carol)

        response = self.client.post(
            reverse("user_reviews:upvote", kwargs={"pk": review.pk}),
            {"next": "https://example.com/leave"},
        )

        self.assertRedirects(response, review.get_absolute_url())

    def test_index_searches_authors_and_review_content(self):
        first = self.create_review()
        second = self.create_review(
            reviewer=self.carol,
            title="Carol reviews the archive",
        )
        ReviewVote.objects.create(
            review=second,
            voter=self.bob,
            value=ReviewVote.Value.UP,
        )

        response = self.client.get(
            reverse("user_reviews:index"),
            {"q": "Carol reviews the archive", "sort": "upvoted"},
        )

        self.assertEqual(list(response.context["page_obj"]), [second])
        self.assertNotContains(response, first.title)

    def test_index_offers_editor_when_user_already_reviewed(self):
        review = self.create_review()
        self.client.force_login(self.alice)

        response = self.client.get(reverse("user_reviews:index"))

        self.assertContains(
            response,
            reverse("user_reviews:edit", kwargs={"pk": review.pk}),
        )
        self.assertContains(
            response,
            f'href="{reverse("user_reviews:create")}"',
            count=1,
        )
        self.assertNotContains(
            response,
            (
                'class="button button--primary" '
                f'href="{reverse("user_reviews:create")}"'
            ),
        )

    def test_new_interface_copy_has_german_translation(self):
        self.client.force_login(self.alice)
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "de"
        response = self.client.get(reverse("user_reviews:index"))

        self.assertContains(response, "Nutzerrezensionen")
        self.assertContains(response, "Rezensionen über Anbloq")
        self.assertContains(response, "Neueste zuerst")
        self.assertContains(response, "<span>Feedback geben</span>", count=1, html=True)
        self.assertContains(response, "Neue Rezension")
