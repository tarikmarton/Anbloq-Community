from datetime import timedelta
from io import BytesIO

from django.contrib.auth.models import User
from django.http import QueryDict
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from ..forms import PostForm
from ..models import Category, Poll, PollOption, PollVote, Post


class ShareImageTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(username="sharer", password="test-pass-123")
        self.category = Category.objects.create(name="Sharing")
        self.post = Post.objects.create(
            title="A thread that deserves a proper link preview with a rather long title " * 2,
            content="Body.",
            author=self.author,
            category=self.category,
        )

    def test_share_image_is_a_1200_by_630_png(self):
        response = self.client.get(reverse("post_share_image", args=[self.post.slug]))

        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(response["Cache-Control"], "no-cache")
        self.assertEqual(Image.open(BytesIO(response.content)).size, (1200, 630))

    def test_blog_page_uses_its_share_image(self):
        response = self.client.get(self.post.get_absolute_url())

        self.assertContains(response, reverse("post_share_image", args=[self.post.slug]))
        self.assertContains(response, 'property="og:image:width" content="1200"', html=False)

    def test_nsfw_blogs_have_no_share_image(self):
        self.post.is_nsfw = True
        self.post.save()

        self.assertEqual(self.client.get(reverse("post_share_image", args=[self.post.slug])).status_code, 404)


class PollTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(username="pollster", password="test-pass-123")
        self.voter = User.objects.create_user(username="voter", password="test-pass-123")
        self.category = Category.objects.create(name="Polls")

    def poll_form(self, options, duration=""):
        data = QueryDict(mutable=True)
        data.update(
            {
                "title": "Should archives keep deleted accounts visible?",
                "category": self.category.pk,
                "content": "A question for the community about durable archives.",
                "tags_text": "",
                "sources_text": "",
                "poll_options": options,
                "poll_duration": duration,
            }
        )
        return PostForm(data=data, user=self.author)

    def create_poll(self, options="Yes\nNo\nUndecided", duration=""):
        # Published polls remain readable and usable after poll creation retires.
        post = Post.objects.create(
            title="An archived community poll", content="An existing discussion.",
            author=self.author, category=self.category, post_type=Post.PostType.POLL,
        )
        poll = Poll.objects.create(post=post,
            closes_at=timezone.now() + timedelta(days=int(duration)) if duration else None)
        PollOption.objects.bulk_create([
            PollOption(poll=poll, text=text, position=index)
            for index, text in enumerate(options.splitlines())
        ])
        return post

    def test_new_posts_ignore_legacy_poll_fields(self):
        form = self.poll_form("Yes\nNo", duration="7")
        self.assertNotIn("poll_options", form.fields)
        self.assertNotIn("poll_duration", form.fields)
        self.assertTrue(form.is_valid(), form.errors)
        post = form.save(author=self.author)
        self.assertEqual(post.post_type, Post.PostType.DISCUSSION)
        self.assertFalse(Poll.objects.exists())

    def test_member_can_vote_and_change_the_vote(self):
        post = self.create_poll()
        yes, no = list(post.poll.options.all())[:2]
        self.client.force_login(self.voter)
        url = reverse("post_poll_vote", args=[post.slug])

        self.client.post(url, {"option": yes.pk})
        self.client.post(url, {"option": no.pk})

        self.assertEqual(PollVote.objects.filter(poll=post.poll).count(), 1)
        self.assertEqual(PollVote.objects.get(poll=post.poll).option, no)
        response = self.client.get(post.get_absolute_url())
        self.assertContains(response, "poll-option--chosen")
        self.assertContains(response, "100%")
        self.assertContains(response, "Your vote")

    def test_closed_or_locked_polls_take_no_votes(self):
        post = self.create_poll()
        option = post.poll.options.first()
        Poll.objects.filter(pk=post.poll.pk).update(closes_at=timezone.now() - timedelta(minutes=1))
        self.client.force_login(self.voter)

        self.client.post(reverse("post_poll_vote", args=[post.slug]), {"option": option.pk})

        self.assertFalse(PollVote.objects.exists())

    def test_visitors_see_results_and_a_login_prompt(self):
        post = self.create_poll()

        response = self.client.get(post.get_absolute_url())
        vote = self.client.post(reverse("post_poll_vote", args=[post.slug]), {"option": post.poll.options.first().pk})

        self.assertContains(response, "Log in to vote")
        self.assertNotContains(response, 'type="radio" name="option"')
        self.assertEqual(vote.status_code, 302)
        self.assertFalse(PollVote.objects.exists())

    def test_option_from_another_poll_is_rejected(self):
        post = self.create_poll()
        other = self.create_poll(options="A\nB")
        self.client.force_login(self.voter)

        response = self.client.post(
            reverse("post_poll_vote", args=[post.slug]),
            {"option": other.poll.options.first().pk},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(PollVote.objects.exists())

    def test_edit_form_has_no_poll_fields(self):
        post = self.create_poll()

        self.assertNotIn("poll_options", PostForm(instance=post, user=self.author).fields)
        self.assertEqual(PollOption.objects.filter(poll=post.poll).count(), 3)

    def test_post_composer_has_no_poll_controls(self):
        self.client.force_login(self.author)
        response = self.client.get(reverse("create_post"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "data-poll-composer")
        self.assertNotContains(response, 'name="poll_options"')
        self.assertNotContains(response, "poll-composer.js")
