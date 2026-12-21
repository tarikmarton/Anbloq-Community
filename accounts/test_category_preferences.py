from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse

from discussions.models import Category, Comment, Post, SavedPost, Tag
from moderation.models import SafetyStatus

from .category_preferences import default_hidden_category_slugs
from .models import Notification


class CategoryPreferenceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.author = User.objects.create_user(username="category-author")
        self.reader = User.objects.create_user(username="category-reader")
        self.adult = Category.objects.get(slug="18-plus")
        self.erotic = Category.objects.get(slug="erotic-writing-and-art")
        self.crime = Category.objects.get(slug="true-crime")
        self.politics = Category.objects.get(slug="politics")
        self.eu = Category.objects.get(slug="europe--eu")
        self.hidden = self.post("Filtered writing archive", self.adult, self.erotic, nsfw=True)
        self.visible = self.post("Case history archive", self.adult, self.crime, nsfw=True)
        self.normal = self.post("Parliament archive", self.politics, self.eu)
        self.tag = Tag.objects.create(name="FilteredWritingArchive")
        self.hidden.tags.add(self.tag)
        # These tests exercise explicit personal filters, not startup defaults.
        self.hidden_slugs = [self.erotic.slug, "kink-and-fetish"]
        self.reader.profile.hidden_category_slugs = self.hidden_slugs
        self.reader.profile.save(update_fields=["hidden_category_slugs"])
        SafetyStatus.objects.update_or_create(user=self.reader, defaults={"show_nsfw": True})
        self.client.force_login(self.reader)

    def post(self, title, category, subcategory=None, nsfw=False):
        return Post.objects.create(title=title, content=f"Context for {title}.", author=self.author,
                                   category=category, subcategory=subcategory, is_nsfw=nsfw)

    def save_filters(self, slugs):
        return self.client.post(reverse("settings"), {"section": "categories", "hidden_category_slugs": slugs})

    def test_new_accounts_start_with_all_categories_enabled(self):
        self.assertEqual(default_hidden_category_slugs(), [])
        self.assertEqual(self.author.profile.hidden_category_slugs, [])
        SafetyStatus.objects.update_or_create(user=self.author, defaults={"show_nsfw": True})
        self.client.force_login(self.author)
        response = self.client.get(reverse("home"))
        self.assertContains(response, self.hidden.title)
        self.assertContains(response, self.visible.title)
        self.assertContains(response, self.normal.title)
        self.assertIn(self.tag, response.context["active_tags"])

    def test_explicitly_hidden_categories_are_filtered(self):
        for slug in self.hidden_slugs:
            self.post(f"Personally filtered {slug}", self.adult, Category.objects.get(slug=slug), nsfw=True)
        response = self.client.get(reverse("home"))
        self.assertEqual({post.pk for post in response.context["posts"]}, {self.normal.pk, self.visible.pk})

    def test_guest_adult_confirmation_does_not_add_category_filters(self):
        self.client.logout()
        session = self.client.session
        session["guest_nsfw"] = "show"
        session.save()
        response = self.client.get(reverse("home"))
        self.assertContains(response, self.visible.title)
        self.assertContains(response, self.hidden.title)

    def test_can_enable_one_hidden_category_without_enabling_the_others(self):
        defaults = self.hidden_slugs
        self.assertEqual(self.save_filters([slug for slug in defaults if slug != self.erotic.slug]).status_code, 302)
        self.reader.profile.refresh_from_db()
        self.assertNotIn(self.erotic.slug, self.reader.profile.hidden_category_slugs)
        self.assertIn("kink-and-fetish", self.reader.profile.hidden_category_slugs)
        self.assertContains(self.client.get(reverse("home")), self.hidden.title)

    def test_explicitly_empty_selection_persists_and_is_not_replaced_by_defaults(self):
        self.save_filters([])
        self.reader.profile.refresh_from_db()
        self.assertEqual(self.reader.profile.hidden_category_slugs, [])
        self.assertContains(self.client.get(reverse("home")), self.hidden.title)
        self.assertContains(self.client.get(self.hidden.get_absolute_url()), self.hidden.content)

    def test_category_choice_does_not_bypass_nsfw_confirmation(self):
        self.save_filters([])
        SafetyStatus.objects.filter(user=self.reader).update(show_nsfw=False)
        self.assertNotContains(self.client.get(reverse("home")), self.hidden.title)
        response = self.client.get(self.hidden.get_absolute_url())
        self.assertContains(response, "This blog is marked NSFW")
        self.assertNotContains(response, self.hidden.content)

    def test_disabling_parent_hides_children_everywhere_and_only_for_that_user(self):
        self.save_filters([self.politics.slug])
        for url in [reverse("home"), reverse("archive"), self.eu.get_absolute_url(), self.politics.get_absolute_url()]:
            with self.subTest(url=url):
                self.assertNotContains(self.client.get(url), self.normal.title)
        response = self.client.get(reverse("home"))
        self.assertNotIn(self.politics.pk, [category.pk for category in response.context["primary_categories"]])
        self.client.force_login(self.author)
        self.assertContains(self.client.get(reverse("home")), self.normal.title)
        self.author.profile.refresh_from_db()
        self.assertEqual(self.author.profile.hidden_category_slugs, default_hidden_category_slugs())

    def test_disabling_one_subcategory_keeps_siblings_and_parent_visible(self):
        sibling = self.post("Another political region", self.politics, Category.objects.get(slug="united-states"))
        self.save_filters([self.eu.slug])
        response = self.client.get(self.politics.get_absolute_url())
        self.assertNotContains(response, self.normal.title)
        self.assertContains(response, sibling.title)
        self.assertNotIn(self.eu, response.context["child_categories"])

    def test_search_filters_posts_comments_forums_tags_and_counts_before_ranking(self):
        Comment.objects.create(post=self.hidden, author=self.author, content="Filtered writing archive response")
        response = self.client.get(reverse("search"), {"q": "Filtered writing archive", "all": "1"})
        self.assertEqual(response.context["counts"]["blogs"], 0)
        self.assertEqual(response.context["counts"]["comments"], 0)
        tags = self.client.get(reverse("search"), {"q": self.tag.name})
        self.assertEqual(tags.context["tags"], [])
        forums = self.client.get(reverse("search"), {"q": '"Erotic Writing & Art"'})
        self.assertEqual(forums.context["forums"], [])

    def test_archive_tag_profile_and_feed_fragments_respect_filters(self):
        for url, params in [(reverse("archive"), {}), (self.tag.get_absolute_url(), {}),
                            (reverse("profile", args=[self.author.username]), {}),
                            (reverse("home"), {"feed_fragment": "1"}),
                            (reverse("home"), {"category": self.erotic.slug})]:
            with self.subTest(url=url, params=params):
                self.assertNotContains(self.client.get(url, params), self.hidden.title)

    def test_direct_post_and_pdf_require_reenabling_category(self):
        response = self.client.get(self.hidden.get_absolute_url())
        self.assertContains(response, "Category hidden")
        self.assertNotContains(response, self.hidden.title)
        self.assertNotContains(response, self.hidden.content)
        self.assertRedirects(self.client.get(reverse("post_pdf", args=[self.hidden.slug])),
                             self.hidden.get_absolute_url(), fetch_redirect_response=False)
        self.client.force_login(self.author)
        self.assertContains(self.client.get(self.hidden.get_absolute_url()), self.hidden.content)

    def test_saved_items_notifications_and_counter_do_not_leak_hidden_discussions(self):
        SavedPost.objects.create(user=self.reader, post=self.hidden)
        Comment.objects.create(post=self.hidden, author=self.author, content="A new saved discussion response")
        notice = Notification.objects.get(recipient=self.reader)
        self.assertNotContains(self.client.get(reverse("saved_posts")), self.hidden.title)
        inbox = self.client.get(reverse("notifications"))
        self.assertEqual(inbox.context["unread_notification_count"], 0)
        self.assertNotContains(inbox, self.hidden.title)
        self.assertEqual(self.client.post(reverse("open_notification", args=[notice.pk])).status_code, 404)
        self.save_filters([])
        self.assertContains(self.client.get(reverse("saved_posts")), self.hidden.title)
        self.assertEqual(self.client.get(reverse("notifications")).context["unread_notification_count"], 1)

    def test_settings_retain_hidden_choices_and_are_not_changed_by_other_sections(self):
        response = self.client.get(reverse("settings"))
        self.assertContains(response, 'id="categories"')
        self.assertContains(response, f'value="{self.erotic.slug}" checked')
        self.client.post(reverse("settings"), {"section": "safety", "show_nsfw": "on"})
        self.reader.profile.refresh_from_db()
        self.assertEqual(self.reader.profile.hidden_category_slugs, self.hidden_slugs)

    def test_invalid_choices_are_rejected_without_overwriting_preferences(self):
        response = self.save_filters(["not-a-category"])
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["category_form"].errors)
        self.reader.profile.refresh_from_db()
        self.assertEqual(self.reader.profile.hidden_category_slugs, self.hidden_slugs)

    def test_authentication_and_csrf_are_required(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.reader)
        self.assertEqual(csrf_client.post(reverse("settings"), {"section": "categories"}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.save_filters([]).status_code, 302)

    def test_personal_filters_do_not_change_public_archive_feeds(self):
        self.save_filters([self.politics.slug])
        self.assertContains(self.client.get(reverse("feed_latest")), self.normal.get_absolute_url())

    def test_guests_can_enable_categories_for_their_session_without_enabling_nsfw(self):
        self.client.logout()
        url = reverse("guest_category_settings")
        self.assertContains(self.client.get(url), 'id="hide-category-')
        self.assertEqual(self.client.post(url, {"hidden_category_slugs": []}).status_code, 302)
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        self.assertNotContains(self.client.get(reverse("home")), self.hidden.title)
        session = self.client.session
        session["guest_nsfw"] = "show"
        session.save()
        self.assertContains(self.client.get(reverse("home")), self.hidden.title)
        other_guest = Client()
        self.assertNotContains(other_guest.get(reverse("home")), self.hidden.title)

    def test_guest_preferences_cannot_override_account_preferences(self):
        self.client.logout()
        self.client.post(reverse("guest_category_settings"), {"hidden_category_slugs": []})
        self.client.force_login(self.reader)
        self.assertNotContains(self.client.get(reverse("home")), self.hidden.title)
        self.assertRedirects(self.client.get(reverse("guest_category_settings")),
                             f"{reverse('settings')}#categories", fetch_redirect_response=False)

    def test_guest_preferences_validate_categories_and_require_csrf(self):
        self.client.logout()
        response = self.client.post(reverse("guest_category_settings"), {"hidden_category_slugs": ["unknown"]})
        self.assertTrue(response.context["category_form"].errors)
        self.assertNotIn("hidden_category_slugs", self.client.session)
        self.assertEqual(Client(enforce_csrf_checks=True).post(reverse("guest_category_settings"), {}).status_code, 403)

    def test_oldest_profile_comment_still_includes_other_authors_visible_threads(self):
        Comment.objects.create(post=self.hidden, author=self.reader, content="An old hidden comment")
        visible_comment = Comment.objects.create(post=self.normal, author=self.reader, content="An old visible comment")
        response = self.client.get(reverse("profile", args=[self.reader.username]))
        self.assertEqual(response.context["oldest_comment"].pk, visible_comment.pk)
