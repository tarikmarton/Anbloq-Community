from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from ..models import Category, Comment, Post, SavedPost


class PostInteractionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="interaction-user", password="test-pass-123"
        )
        self.category = Category.objects.create(
            name="Interaction tests", description="Test category"
        )
        self.post = Post.objects.create(
            title="A durable interaction test post",
            content="Enough content to test voting and saving without a page reload.",
            author=self.user,
            category=self.category,
            post_type=Post.PostType.DISCUSSION,
        )
        self.client.force_login(self.user)

    def test_ajax_vote_returns_updated_state_and_counts(self):
        response = self.client.post(
            reverse("toggle_upvote", args=[self.post.slug]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(), {"vote": "upvote", "upvotes": 1, "downvotes": 0}
        )

        response = self.client.post(
            reverse("toggle_downvote", args=[self.post.slug]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(), {"vote": "downvote", "upvotes": 0, "downvotes": 1}
        )

    def test_ajax_save_returns_updated_state(self):
        response = self.client.post(
            reverse("toggle_save", args=[self.post.slug]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"saved": True})
        self.assertTrue(SavedPost.objects.filter(user=self.user, post=self.post).exists())

        response = self.client.post(
            reverse("toggle_save", args=[self.post.slug]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"saved": False})
        self.assertFalse(SavedPost.objects.filter(user=self.user, post=self.post).exists())

    def test_vote_on_reply_updates_only_its_tally_and_can_be_switched_or_removed(self):
        other = User.objects.create_user(username="comment-voter")
        root = Comment.objects.create(post=self.post, author=other, content="Parent comment.")
        reply = Comment.objects.create(post=self.post, author=other, parent_comment=root, content="A reply.")
        reply.upvotes.add(other)
        url = reverse("toggle_comment_vote", args=[reply.pk])

        for action, vote, upvotes, downvotes in (
            ("upvote", "upvote", 2, 0),
            ("downvote", "downvote", 1, 1),
            ("downvote", "", 1, 0),
        ):
            with self.subTest(action=action, vote=vote):
                response = self.client.post(url, {"vote": action}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
                self.assertEqual(response.json(), {"vote": vote, "upvotes": upvotes, "downvotes": downvotes})
                comments = self.client.get(self.post.get_absolute_url()).context["comments"].object_list
                self.assertEqual(comments[0].vote_counts, {"upvote": 0, "downvote": 0})
                self.assertEqual(comments[1].vote_counts, {"upvote": upvotes, "downvote": downvotes})
                self.assertEqual(comments[1].user_vote, vote)

        self.assertFalse(self.post.upvotes.exists())
        self.assertFalse(self.post.downvotes.exists())

    def test_comment_vote_form_returns_to_the_target_and_renders_its_selected_vote(self):
        comment = Comment.objects.create(post=self.post, author=self.user, content="A public comment.")
        url = reverse("toggle_comment_vote", args=[comment.pk])
        response = self.client.post(url, {"vote": "upvote"})
        self.assertRedirects(response, f"{self.post.get_absolute_url()}?comment={comment.pk}#comment-{comment.pk}")
        detail = self.client.get(self.post.get_absolute_url())
        self.assertContains(detail, 'name="vote" value="upvote" aria-pressed="true"')
        self.assertContains(detail, 'name="vote" value="downvote" aria-pressed="false"')

        self.client.logout()
        detail = self.client.get(self.post.get_absolute_url())
        self.assertNotContains(detail, url)
        self.assertEqual(detail.context["comments"].object_list[0].vote_counts, {"upvote": 1, "downvote": 0})

    def test_comment_vote_rejects_invalid_requests_and_hidden_or_removed_content(self):
        author = User.objects.create_user(username="comment-author")
        self.post.author = author
        self.post.save(update_fields=["author"])
        comment = Comment.objects.create(post=self.post, author=author, content="A public comment.")
        url = reverse("toggle_comment_vote", args=[comment.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"vote": "invalid"}).status_code, 400)
        self.assertEqual(Client().post(url, {"vote": "upvote"}).status_code, 302)

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post(url, {"vote": "upvote"}).status_code, 403)

        self.post.is_nsfw = True
        self.post.save(update_fields=["is_nsfw"])
        self.assertEqual(self.client.post(url, {"vote": "upvote"}).status_code, 404)
        self.post.is_nsfw = False
        self.post.save(update_fields=["is_nsfw"])
        comment.deleted = True
        comment.save(update_fields=["deleted"])
        self.assertEqual(self.client.post(url, {"vote": "upvote"}).status_code, 404)
        self.assertNotContains(self.client.get(self.post.get_absolute_url()), url)
        self.assertFalse(comment.upvotes.exists())

    def test_post_detail_enables_no_reload_interactions(self):
        response = self.client.get(self.post.get_absolute_url())

        self.assertContains(response, "discussions/js/post-interactions.js")
        self.assertContains(response, 'data-post-interaction="vote"', count=2)
        self.assertContains(response, 'data-post-interaction="save"', count=1)

    def test_delete_post_rejects_get(self):
        response = self.client.get(reverse("delete_post", args=[self.post.slug]))
        self.assertEqual(response.status_code, 405)
        self.post.refresh_from_db()
        self.assertFalse(self.post.deleted)

    def test_blog_options_preserve_author_actions_and_delete_confirmation(self):
        response = self.client.get(self.post.get_absolute_url())
        self.assertContains(response, "discussions/js/post-actions.js")
        self.assertContains(response, 'data-post-actions', count=1)
        self.assertContains(response, reverse("edit_post", args=[self.post.slug]))
        self.assertContains(response, reverse("delete_post", args=[self.post.slug]))
        self.assertContains(response, 'data-confirm=')
        self.assertContains(response, reverse("post_pdf", args=[self.post.slug]))
        self.assertNotContains(response, reverse("report_post", args=[self.post.slug]))
        self.assertNotContains(response, 'class="action-row__tools"')

    def test_blog_options_hide_author_and_moderation_actions_from_other_readers(self):
        reader = User.objects.create_user(username="other-reader", password="test-pass-123")
        self.client.force_login(reader)
        response = self.client.get(self.post.get_absolute_url())
        self.assertContains(response, reverse("report_post", args=[self.post.slug]))
        self.assertNotContains(response, reverse("edit_post", args=[self.post.slug]))
        self.assertNotContains(response, reverse("delete_post", args=[self.post.slug]))
        self.assertNotContains(response, reverse("moderate_post", args=[self.post.pk]))

    def test_guest_blog_options_keep_save_pdf_and_report_available(self):
        self.client.logout()
        response = self.client.get(self.post.get_absolute_url())
        self.assertContains(response, 'data-post-actions')
        self.assertContains(response, reverse("toggle_save", args=[self.post.slug]))
        self.assertContains(response, reverse("post_pdf", args=[self.post.slug]))
        self.assertContains(response, reverse("report_post", args=[self.post.slug]))
        self.assertNotContains(response, reverse("edit_post", args=[self.post.slug]))

    def test_moderator_blog_options_include_management_and_deletion(self):
        moderator = User.objects.create_superuser(
            username="blog-moderator", email="moderator@example.com", password="test-pass-123"
        )
        self.client.force_login(moderator)
        response = self.client.get(self.post.get_absolute_url())
        self.assertContains(response, reverse("moderate_post", args=[self.post.pk]))
        self.assertContains(response, reverse("delete_post", args=[self.post.slug]))
        self.assertNotContains(response, reverse("edit_post", args=[self.post.slug]))

    def test_delete_post_accepts_post(self):
        response = self.client.post(reverse("delete_post", args=[self.post.slug]))
        self.assertEqual(response.status_code, 302)
        self.post.refresh_from_db()
        self.assertTrue(self.post.deleted)
