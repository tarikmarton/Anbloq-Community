from datetime import date
from html.parser import HTMLParser

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import translation

from accounts.models import Profile, ProfileBadgePreference
from user_reviews.models import UserReview
from ..models import Category, Comment, Post
from ..templatetags.badges import badge


class BadgeMarkupParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.link_depth = 0
        self.badges_in_links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self.link_depth += 1
        if "badge-info-trigger" in attrs.get("class", "") and self.link_depth:
            self.badges_in_links.append(attrs)

    def handle_endtag(self, tag):
        if tag == "a":
            self.link_depth -= 1


class BadgeInfoMarkupTests(SimpleTestCase):
    def test_all_badges_offer_a_short_name_and_click_description(self):
        for kind in ("admin", "developer", "moderator", "founder", "verified"):
            with self.subTest(kind=kind):
                html = str(badge(kind))
                self.assertIn('type="button"', html)
                self.assertIn('aria-controls="badge-info-panel"', html)
                self.assertIn('aria-expanded="false"', html)
                self.assertIn('data-badge-description=', html)
                self.assertIn('title=', html)

    def test_german_names_and_descriptions(self):
        with translation.override("de"):
            html = str(badge("founder"))
            self.assertIn('title="Founder Badge"', html)
            self.assertIn("frühen Anbloq-Phase", html)
            self.assertIn("Developer Badge", str(badge("developer")))


class BadgeInfoPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="badge-author")
        self.user.profile.role = Profile.Role.DEVELOPER
        self.user.profile.save()
        self.post = Post.objects.create(title="A badge author post", content="Public content for the badge test.",
            author=self.user, category=Category.objects.create(name="Badges"))
        self.client.force_login(self.user)

    def assert_accessible_badges(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="badge-info-panel"', count=1)
        self.assertContains(response, "discussions/js/badge-info.js")
        self.assertContains(response, 'data-badge-name="Developer Badge"')
        parser = BadgeMarkupParser()
        parser.feed(response.content.decode())
        self.assertFalse(parser.badges_in_links, "Badge buttons must be outside profile links.")

    def test_profile_and_account_menu_have_independent_badge_buttons(self):
        self.assert_accessible_badges(self.client.get(reverse("profile", args=[self.user.username])))

    def test_feed_badges_do_not_nest_inside_profile_links(self):
        self.assert_accessible_badges(self.client.get(reverse("home")))

    def test_post_badges_do_not_nest_inside_profile_links(self):
        self.assert_accessible_badges(self.client.get(self.post.get_absolute_url()))

    def test_forum_badges_do_not_nest_inside_profile_links(self):
        self.assert_accessible_badges(self.client.get(self.post.category.get_absolute_url()))


@override_settings(FOUNDER_ERA_UNTIL=date(2000, 1, 1))
class MemberBadgeVisibilityTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser(username="badge-owner")
        self.post = Post.objects.create(
            title="A public thread",
            content="A public thread by a member with profile badges.",
            author=self.owner,
            category=Category.objects.create(name="Profile badges"),
        )
        Comment.objects.create(post=self.post, author=self.owner, content="A comment by the badge owner.")
        UserReview.objects.create(reviewer=self.owner, title="A review", body="A review by the badge owner.")
        self.settings_url = reverse("settings")
        self.profile_url = reverse("profile", args=[self.owner.username])

    def test_members_can_show_some_badges_hide_all_and_restore_them_across_anbloq(self):
        response = self.client.get(self.profile_url)
        self.assertContains(response, 'data-badge-name="Verified Badge"', count=2)
        self.assertContains(response, 'data-badge-name="Admin Badge"', count=2)

        for visible in (["verified"], [], ["verified", "admin"]):
            with self.subTest(visible=visible):
                self.client.force_login(self.owner)
                response = self.client.post(self.settings_url, {
                    "section": "profile_badges", "visible_badges": visible,
                })
                self.assertRedirects(response, f"{self.settings_url}#profile-badges", fetch_redirect_response=False)
                settings = self.client.get(self.settings_url)
                self.assertEqual(settings.context["badge_form"]["visible_badges"].value(), visible)
                for kind, name in (("verified", "Verified Badge"), ("admin", "Admin Badge")):
                    self.assertContains(settings, f'data-badge-name="{name}"', count=int(kind in visible))

                self.client.logout()
                for url, count in (
                    (self.profile_url, 2),
                    (reverse("home"), 1),
                    (self.post.get_absolute_url(), 2),
                    (reverse("user_reviews:index"), 1),
                ):
                    with self.subTest(url=url):
                        page = self.client.get(url)
                        for kind, name in (("verified", "Verified Badge"), ("admin", "Admin Badge")):
                            self.assertContains(page, f'data-badge-name="{name}"', count=count if kind in visible else 0)
                forum = self.client.get(self.post.category.get_absolute_url())
                for kind, name in (("verified", "Verified Badge"), ("admin", "Admin Badge")):
                    assertion = self.assertContains if kind in visible else self.assertNotContains
                    assertion(forum, f'data-badge-name="{name}"')

    def test_badge_preferences_belong_to_each_author(self):
        another_admin = User.objects.create_superuser(username="another-admin")
        Post.objects.create(
            title="Another admin's thread", content="This author still shows both badges.",
            author=another_admin, category=self.post.category,
        )
        ProfileBadgePreference.objects.create(profile=self.owner.profile, hidden_kinds=["admin"])

        feed = self.client.get(reverse("home"))
        self.assertContains(feed, 'data-badge-name="Admin Badge"', count=1)
        self.assertContains(feed, 'data-badge-name="Verified Badge"', count=2)

    def test_unearned_badge_cannot_be_selected_or_changed_for_another_user(self):
        reader = User.objects.create_user(username="badge-reader")
        self.client.force_login(reader)
        response = self.client.post(self.settings_url, {
            "section": "profile_badges", "visible_badges": ["admin"], "profile": self.owner.profile.pk,
        })
        self.assertFormError(
            response.context["badge_form"], "visible_badges",
            "Select a valid choice. admin is not one of the available choices.",
        )
        self.assertFalse(ProfileBadgePreference.objects.exists())

    def test_unavailable_badge_keeps_its_saved_visibility(self):
        ProfileBadgePreference.objects.create(profile=self.owner.profile, hidden_kinds=["founder"])
        self.client.force_login(self.owner)
        self.client.post(self.settings_url, {"section": "profile_badges", "visible_badges": ["admin"]})
        preference = ProfileBadgePreference.objects.get(profile=self.owner.profile)
        self.assertEqual(preference.hidden_kinds, ["founder", "verified"])
