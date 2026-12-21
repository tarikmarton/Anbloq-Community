from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ..forms import PostForm, SearchForm, TraceForm
from ..models import Category, Post, Prediction


class RetiredPredictionTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(username="legacy-author")
        self.category = Category.objects.create(name="Legacy discussions")
        self.post = Post.objects.create(
            title="An existing discussion", content="Original context.",
            author=self.author, category=self.category, post_type="prediction",
        )
        self.prediction = Prediction.objects.create(
            post=self.post, claim="An archived statement.",
            resolves_on=timezone.localdate() + timedelta(days=30),
        )

    def test_prediction_endpoints_are_unavailable(self):
        self.client.force_login(self.author)
        for path in ("/predictions/", f"/blogs/{self.post.slug}/prediction/verdict/", f"/blogs/{self.post.slug}/prediction/resolve/"):
            self.assertEqual(self.client.get(path).status_code, 404)
            self.assertEqual(self.client.post(path, {"verdict": "correct"}).status_code, 404)

    def test_creation_search_profile_and_post_have_no_prediction_controls(self):
        for form in (PostForm(user=self.author), TraceForm(user=self.author)):
            self.assertNotIn("prediction_claim", form.fields)
            self.assertNotIn("prediction_resolves_on", form.fields)
        self.assertNotIn("prediction", dict(SearchForm().fields["type"].choices))
        self.assertNotContains(self.client.get(self.post.get_absolute_url()), 'id="prediction"')
        self.assertNotContains(self.client.get(reverse("profile", args=[self.author.username])), "Prediction record")

    def test_retirement_keeps_posts_claims_and_legacy_records(self):
        migration = import_module("discussions.migrations.0047_retire_predictions")
        editor = SimpleNamespace(connection=connection)
        for _ in range(2):
            migration.retire_predictions(apps, editor)
        self.post.refresh_from_db()
        self.assertEqual(self.post.post_type, Post.PostType.DISCUSSION)
        self.assertEqual(self.post.content, "Original context.\n\n> An archived statement.")
        self.assertTrue(Prediction.objects.filter(pk=self.prediction.pk).exists())
        self.assertContains(self.client.get(self.post.get_absolute_url()), "An archived statement.")
