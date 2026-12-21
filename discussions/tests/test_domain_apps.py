from django.test import SimpleTestCase

from accounts.models import Follow, Profile
from discussions import models as discussions_models
from discussions.models import Post
from knowledge.models import Page
from moderation.models import Report, SafetyStatus, SitePolicy
from premium_tools.models import PremiumNote, PremiumUpload
from sources.models import ExternalSource, ExternalThread
from user_reviews.models import ReviewVote, UserReview


class DomainAppBoundaryTests(SimpleTestCase):
    def test_moved_models_belong_to_their_domain_apps(self):
        expected_app_labels = {
            Profile: "accounts",
            Follow: "accounts",
            Page: "knowledge",
            SafetyStatus: "moderation",
            SitePolicy: "moderation",
            Report: "moderation",
            PremiumNote: "premium_tools",
            PremiumUpload: "premium_tools",
            ExternalSource: "sources",
            ExternalThread: "sources",
            UserReview: "user_reviews",
            ReviewVote: "user_reviews",
        }

        for model, expected_app_label in expected_app_labels.items():
            with self.subTest(model=model.__name__):
                self.assertEqual(model._meta.app_label, expected_app_label)

    def test_existing_table_names_are_preserved(self):
        expected_tables = {
            Profile: "discussions_profile",
            Page: "discussions_page",
            SafetyStatus: "discussions_safetystatus",
            PremiumNote: "discussions_premiumnote",
            ExternalThread: "discussions_externalthread",
        }

        for model, expected_table in expected_tables.items():
            with self.subTest(model=model.__name__):
                self.assertEqual(model._meta.db_table, expected_table)

    def test_external_threads_reference_native_discussions(self):
        discussion_field = ExternalThread._meta.get_field("discussion_post")
        self.assertIs(discussion_field.remote_field.model, Post)

    def test_legacy_model_imports_resolve_to_domain_models(self):
        self.assertIs(discussions_models.Profile, Profile)
        self.assertIs(discussions_models.Page, Page)
        self.assertIs(discussions_models.SafetyStatus, SafetyStatus)
        self.assertIs(discussions_models.PremiumNote, PremiumNote)
        self.assertIs(discussions_models.ExternalThread, ExternalThread)
