import importlib
import io
import secrets
import tempfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
from django.apps import apps
from django.contrib.admin.models import LogEntry
from django.contrib.admin.sites import AdminSite
from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils.html import escape

from accounts.admin import ProfileAdmin
from accounts.forms import ProfileSettingsForm, RegistrationForm
from accounts.models import Profile
from accounts.roles import can_manage_posts
from discussions.models import Category, Post, PostImage, PostSource
from discussions.models.taxonomy import ADULT_FORUM_SLUG

REGISTRATION_PASSWORD = secrets.token_urlsafe(24)


@override_settings(ANBLOQ_REQUIRE_EMAIL_VERIFICATION=False)
class PlatformRoleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user(username="post-owner")
        self.member = User.objects.create_user(username="ordinary-reader")
        self.moderator = User.objects.create_user(username="team-moderator")
        self.developer = User.objects.create_user(username="team-developer")
        for user, role in ((self.moderator, Profile.Role.MODERATOR), (self.developer, Profile.Role.DEVELOPER)):
            user.profile.role = role
            user.profile.save()
        self.admin = User.objects.create_superuser(username="team-admin", email="root@example.com", password="test-only")
        self.category = Category.objects.create(name="Role tests")
        self.post = Post.objects.create(title="A post to moderate", content="The original public text.",
            author=self.owner, category=self.category)

    def form_data(self, **kwargs):
        return {"title": self.post.title, "content": self.post.content,
                "category": self.category.pk, "subcategory": "", **kwargs}

    def test_only_platform_roles_and_admins_have_post_management_rights(self):
        self.assertFalse(can_manage_posts(AnonymousUser()))
        self.assertFalse(can_manage_posts(self.member))
        for user in (self.admin, self.developer, self.moderator):
            self.assertTrue(can_manage_posts(user))
        self.developer.is_active = False
        self.assertFalse(can_manage_posts(self.developer))

    def test_role_accounts_do_not_gain_django_staff_or_superuser_access(self):
        for user in (self.developer, self.moderator):
            self.assertFalse(user.is_staff)
            self.assertFalse(user.is_superuser)
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("admin:index")).status_code, 302)
            self.assertEqual(self.client.get(reverse("manage_posts")).status_code, 200)

    def test_members_and_anonymous_users_cannot_manage_or_delete_foreign_posts(self):
        self.assertEqual(self.client.get(reverse("manage_posts")).status_code, 302)
        self.client.force_login(self.member)
        for url in (reverse("manage_posts"), reverse("moderate_post", args=[self.post.pk]),
                    reverse("edit_post", args=[self.post.slug])):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(reverse("moderate_post", args=[self.post.pk]), self.form_data()).status_code, 403)
        self.assertEqual(self.client.post(reverse("delete_post", args=[self.post.slug])).status_code, 403)
        self.post.refresh_from_db()
        self.assertFalse(self.post.deleted)

    def test_both_roles_can_edit_lock_and_unlock_foreign_posts(self):
        for user in (self.developer, self.moderator):
            self.client.force_login(user)
            response = self.client.post(reverse("moderate_post", args=[self.post.pk]),
                self.form_data(title=f"Changed by {user.username}", content="Moderated text.", locked="on", author=user.pk))
            self.assertRedirects(response, reverse("manage_posts"))
            self.post.refresh_from_db()
            self.assertEqual(self.post.author, self.owner)
            self.assertEqual(self.post.content, "Moderated text.")
            self.assertTrue(self.post.locked)
            self.assertTrue(self.post.edited)
            self.assertTrue(LogEntry.objects.filter(user=user, object_id=str(self.post.pk)).exists())
            self.client.post(reverse("moderate_post", args=[self.post.pk]), self.form_data())
            self.post.refresh_from_db()
            self.assertFalse(self.post.locked)

    def test_shared_edit_route_uses_moderation_form_for_foreign_posts(self):
        self.client.force_login(self.developer)
        response = self.client.get(reverse("edit_post", args=[self.post.slug]))
        self.assertContains(response, "Lock discussion")
        self.assertNotContains(response, 'name="library_sources"')
        self.client.post(reverse("edit_post", args=[self.post.slug]), self.form_data(title="Updated from edit route"))
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, "Updated from edit route")

    def test_moderation_preserves_sources_and_author(self):
        source = PostSource.objects.create(post=self.post, source_url="https://example.com/evidence", title="Evidence")
        self.client.force_login(self.moderator)
        self.client.post(reverse("moderate_post", args=[self.post.pk]), self.form_data(title="Moderated title"))
        source.refresh_from_db()
        self.post.refresh_from_db()
        self.assertEqual(source.source_url, "https://example.com/evidence")
        self.assertEqual(self.post.author, self.owner)

    def test_deletion_by_both_roles_is_logged(self):
        for user in (self.developer, self.moderator, self.admin):
            post = Post.objects.create(title=f"Owned by another member {user.pk}", content="Remove this post.",
                author=self.owner, category=self.category)
            self.client.force_login(user)
            response = self.client.post(reverse("delete_post", args=[post.slug]))
            self.assertRedirects(response, reverse("manage_posts"))
            post.refresh_from_db()
            self.assertTrue(post.deleted)
            self.assertTrue(LogEntry.objects.filter(user=user, object_id=str(post.pk), change_message="Moderation: Deleted post").exists())

    def test_deletion_requires_post_and_csrf(self):
        self.client.force_login(self.developer)
        url = reverse("delete_post", args=[self.post.slug])
        self.assertEqual(self.client.get(url).status_code, 405)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.developer)
        self.assertEqual(csrf_client.post(url).status_code, 403)
        self.post.refresh_from_db()
        self.assertFalse(self.post.deleted)

    def test_unverified_team_member_can_still_remove_harmful_posts(self):
        self.client.force_login(self.moderator)
        with override_settings(ANBLOQ_REQUIRE_EMAIL_VERIFICATION=True):
            response = self.client.post(reverse("moderate_post", args=[self.post.pk]), self.form_data(locked="on"))
            self.assertEqual(response.status_code, 302)
        self.post.refresh_from_db()
        self.assertTrue(self.post.locked)

    def test_team_can_manage_and_remove_stories(self):
        story = Post.objects.create(title="Another member's story", content="", author=self.owner,
            category=self.category, post_type=Post.PostType.TRACE)
        self.client.force_login(self.moderator)
        self.assertContains(self.client.get(reverse("manage_posts")), escape(story.title))
        self.assertEqual(self.client.get(reverse("moderate_post", args=[story.pk])).status_code, 200)
        home = self.client.get(reverse("home"))
        self.assertContains(home, f'data-delete-url="{reverse("delete_trace", args=[story.pk])}"')
        response = self.client.post(reverse("delete_trace", args=[story.pk]), HTTP_ACCEPT="application/json")
        self.assertEqual(response.json()["deleted"], True)
        story.refresh_from_db()
        self.assertTrue(story.deleted)

    def test_normal_member_cannot_remove_someone_elses_story(self):
        story = Post.objects.create(title="Story with owner", content="", author=self.owner,
            category=self.category, post_type=Post.PostType.TRACE)
        self.client.force_login(self.member)
        self.assertEqual(self.client.post(reverse("delete_trace", args=[story.pk])).status_code, 403)

    def test_revoking_role_removes_access_immediately(self):
        self.client.force_login(self.moderator)
        self.assertEqual(self.client.get(reverse("manage_posts")).status_code, 200)
        Profile.objects.filter(user=self.moderator).update(role=Profile.Role.MEMBER)
        self.assertEqual(self.client.get(reverse("manage_posts")).status_code, 403)
        self.assertEqual(self.client.post(reverse("delete_post", args=[self.post.slug])).status_code, 403)

    def test_public_forms_cannot_assign_roles(self):
        self.assertNotIn("role", ProfileSettingsForm(instance=self.member.profile, user=self.member).fields)
        form = RegistrationForm({"username": "self-promoted", "email": "member@example.com",
            "password1": REGISTRATION_PASSWORD, "password2": REGISTRATION_PASSWORD, "role": "developer", "is_staff": "on"})
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertEqual(user.profile.role, Profile.Role.MEMBER)
        self.assertFalse(user.is_staff)
        self.assertFalse(can_manage_posts(user))

    def test_only_superusers_can_assign_role_in_profile_admin(self):
        model_admin = ProfileAdmin(Profile, AdminSite())
        request = RequestFactory().get("/admin/accounts/profile/")
        request.user = self.moderator
        self.assertIn("role", model_admin.get_readonly_fields(request, self.owner.profile))
        self.assertNotIn("role", model_admin.get_form(request, self.owner.profile).base_fields)
        request.user = self.admin
        self.assertNotIn("role", model_admin.get_readonly_fields(request, self.owner.profile))
        self.assertIn("role", model_admin.get_form(request, self.owner.profile).base_fields)

    @override_settings(FOUNDER_ERA_UNTIL=date(2999, 12, 31))
    def test_uploaded_role_badge_precedes_founder_badge_everywhere(self):
        for user, role in ((self.developer, "developer"), (self.moderator, "moderator")):
            response = self.client.get(reverse("profile", args=[user.username]))
            html = response.content.decode()
            self.assertContains(response, "discussions/img/team-badge.png")
            self.assertLess(html.index(f"member-badge--{role}"), html.index("member-badge--founder"))
        normal = self.client.get(reverse("profile", args=[self.member.username]))
        self.assertNotContains(normal, "team-badge.png")

    def test_management_links_only_show_for_authorised_users(self):
        self.client.force_login(self.member)
        normal = self.client.get(self.post.get_absolute_url())
        self.assertNotContains(normal, reverse("moderate_post", args=[self.post.pk]))
        self.client.force_login(self.developer)
        manager = self.client.get(self.post.get_absolute_url())
        self.assertContains(manager, reverse("moderate_post", args=[self.post.pk]))
        self.assertContains(manager, reverse("delete_post", args=[self.post.slug]))
        self.assertContains(manager, reverse("manage_posts"))

    def test_dashboard_filters_and_cache_headers(self):
        removed = Post.objects.create(title="Removed post marker", content="Gone.", deleted=True,
            author=self.owner, category=self.category)
        self.client.force_login(self.moderator)
        active = self.client.get(reverse("manage_posts"))
        self.assertContains(active, self.post.title)
        self.assertNotContains(active, removed.title)
        self.assertEqual(active["Cache-Control"], "private, no-store")
        self.assertContains(self.client.get(reverse("manage_posts"), {"state": "removed"}), removed.title)
        self.assertNotContains(self.client.get(reverse("manage_posts"), {"q": "nonexistent-title"}), self.post.title)

    def test_adult_forum_cannot_be_unmarked(self):
        adult = Category.objects.get(slug=ADULT_FORUM_SLUG)
        self.client.force_login(self.moderator)
        response = self.client.post(reverse("moderate_post", args=[self.post.pk]), self.form_data(category=adult.pk))
        self.assertEqual(response.status_code, 302)
        self.post.refresh_from_db()
        self.assertTrue(self.post.is_nsfw)

    def test_attachment_removal_is_limited_to_selected_post(self):
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            buffer = io.BytesIO()
            Image.new("RGB", (8, 8), "red").save(buffer, format="WEBP")
            image = PostImage.objects.create(post=self.post, image=ContentFile(buffer.getvalue(), name="photo.webp"),
                original_name="photo.webp", width=8, height=8)
            path = image.image.path
            other_post = Post.objects.create(title="Unrelated post", content="Unrelated.", author=self.owner, category=self.category)
            foreign = PostImage.objects.create(post=other_post, image=ContentFile(buffer.getvalue(), name="other.webp"),
                original_name="other.webp", width=8, height=8)
            self.client.force_login(self.moderator)
            url = reverse("moderate_post", args=[self.post.pk])
            invalid = self.client.post(url, self.form_data(remove_images=[foreign.pk]))
            self.assertEqual(invalid.status_code, 200)
            self.assertTrue(Path(path).exists())
            self.client.post(url, self.form_data(remove_images=[image.pk]))
            self.assertFalse(Path(path).exists())
            self.assertTrue(PostImage.objects.filter(pk=foreign.pk).exists())

    def test_existing_staff_roles_are_migrated_without_changing_admins(self):
        staff = User.objects.create_user(username="existing-staff", is_staff=True)
        Profile.objects.filter(user=staff).update(role=Profile.Role.MEMBER)
        migration = importlib.import_module("accounts.migrations.0007_profile_role")
        migration.migrate_existing_moderators(apps, SimpleNamespace(connection=SimpleNamespace(alias="default")))
        staff.profile.refresh_from_db()
        self.admin.profile.refresh_from_db()
        self.assertEqual(staff.profile.role, Profile.Role.MODERATOR)
        self.assertEqual(self.admin.profile.role, Profile.Role.MEMBER)

    def test_deleted_posts_cannot_be_restored_via_form(self):
        self.post.deleted = True
        self.post.save()
        self.client.force_login(self.developer)
        self.assertEqual(self.client.post(reverse("moderate_post", args=[self.post.pk]), self.form_data(deleted="")).status_code, 404)
