from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from discussions.models import Category, Comment, Post, SavedPost
from moderation.models import SafetyStatus

from .deletion import delete_account
from .models import Follow, Notification


@override_settings(ANBLOQ_REQUIRE_EMAIL_VERIFICATION=False)
class NotificationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user(username="thread-owner")
        self.reader = User.objects.create_user(username="reader")
        self.third = User.objects.create_user(username="third-reader")
        self.post = Post.objects.create(
            author=self.owner, category=Category.objects.create(name="Notification tests"),
            title="A lasting discussion", content="Original discussion content.",
        )
        self.client.force_login(self.owner)

    def comment(self, author=None, **kwargs):
        return Comment.objects.create(
            post=self.post, author=author or self.reader,
            content="A new contribution", **kwargs,
        )

    def inbox(self, **kwargs):
        return self.client.get(reverse("notifications"), kwargs)

    def test_new_comment_notifies_author_and_deep_links_to_comment(self):
        comment = self.comment()
        notice = Notification.objects.get(recipient=self.owner)
        self.assertEqual(notice.kind, Notification.Kind.COMMENT)
        self.assertEqual(notice.get_target_url(), f"{self.post.get_absolute_url()}?comment={comment.pk}#comment-{comment.pk}")
        response = self.inbox()
        self.assertContains(response, self.post.title)
        self.assertContains(response, comment.content)
        self.assertContains(response, reverse("open_notification", args=[notice.pk]))
        self.assertEqual(response.context["unread_notification_count"], 1)
        notice.refresh_from_db()
        self.assertIsNone(notice.read_at)

    def test_nested_reply_notifies_parent_and_owner_once(self):
        parent = self.comment()
        SavedPost.objects.create(user=self.reader, post=self.post)
        reply = self.comment(author=self.third, parent_comment=parent)
        notices = Notification.objects.filter(comment=reply)
        self.assertEqual(notices.count(), 2)
        self.assertEqual(notices.get(recipient=self.reader).kind, Notification.Kind.REPLY)
        self.assertEqual(notices.get(recipient=self.owner).kind, Notification.Kind.COMMENT)

    def test_reply_to_owners_comment_has_priority_over_saved_and_post(self):
        parent = self.comment(author=self.owner)
        SavedPost.objects.create(user=self.owner, post=self.post)
        reply = self.comment(parent_comment=parent)
        notice = Notification.objects.get(comment=reply)
        self.assertEqual(notice.recipient, self.owner)
        self.assertEqual(notice.kind, Notification.Kind.REPLY)

    def test_quotes_notify_quoted_author(self):
        quoted = self.comment()
        reply = self.comment(author=self.third, quoted_comment=quoted, quoted_text="contribution")
        self.assertEqual(Notification.objects.get(comment=reply, recipient=self.reader).kind, Notification.Kind.REPLY)

    def test_self_actions_and_edits_do_not_create_duplicates(self):
        self.comment(author=self.owner)
        self.assertFalse(Notification.objects.exists())
        comment = self.comment()
        comment.content = "Edited contribution"
        comment.save()
        self.assertEqual(Notification.objects.count(), 1)

    def test_saved_discussion_updates_stop_after_unsaving(self):
        saved = SavedPost.objects.create(user=self.third, post=self.post)
        self.comment()
        self.assertEqual(Notification.objects.get(recipient=self.third).kind, Notification.Kind.SAVED)
        saved.delete()
        self.comment()
        self.assertEqual(Notification.objects.filter(recipient=self.third).count(), 1)

    def test_follow_view_creates_notification_and_unfollow_removes_it(self):
        self.client.force_login(self.reader)
        url = reverse("toggle_follow", args=[self.owner.username])
        self.assertEqual(self.client.post(url).status_code, 302)
        notice = Notification.objects.get(recipient=self.owner)
        self.assertEqual(notice.kind, Notification.Kind.FOLLOW)
        self.assertEqual(notice.get_target_url(), reverse("profile", args=[self.reader.username]))
        follow = Follow.objects.get()
        follow.save()
        self.assertEqual(Notification.objects.count(), 1)
        self.client.post(url)
        self.assertFalse(Notification.objects.exists())

    def test_comment_form_creates_notification_and_open_marks_only_that_one_read(self):
        self.client.force_login(self.reader)
        response = self.client.post(self.post.get_absolute_url(), {"content": "A submitted response"})
        self.assertEqual(response.status_code, 302)
        notice = Notification.objects.get()
        self.comment()
        self.client.force_login(self.owner)
        response = self.client.post(reverse("open_notification", args=[notice.pk]))
        self.assertRedirects(response, notice.get_target_url())
        notice.refresh_from_db()
        first_read = notice.read_at
        self.assertIsNotNone(first_read)
        self.client.post(reverse("open_notification", args=[notice.pk]))
        notice.refresh_from_db()
        self.assertEqual(notice.read_at, first_read)
        self.assertEqual(self.inbox().context["unread_notification_count"], 1)

    def test_read_all_is_private_and_unread_filter_updates(self):
        self.comment()
        Follow.objects.create(follower=self.owner, following=self.reader)
        self.client.post(reverse("read_all_notifications"))
        self.assertEqual(Notification.objects.filter(recipient=self.owner, read_at__isnull=True).count(), 0)
        self.assertEqual(Notification.objects.filter(recipient=self.reader, read_at__isnull=True).count(), 1)
        self.assertContains(self.inbox(filter="unread"), "No unread notifications")
        self.assertNotContains(self.inbox(filter="unread"), self.post.title)
        self.assertContains(self.inbox(), self.post.title)

    def test_cannot_open_another_users_notification(self):
        self.comment()
        notice = Notification.objects.get()
        self.client.force_login(self.third)
        self.assertEqual(self.client.post(reverse("open_notification", args=[notice.pk])).status_code, 404)
        notice.refresh_from_db()
        self.assertIsNone(notice.read_at)

    def test_login_post_and_csrf_required(self):
        self.comment()
        notice = Notification.objects.get()
        actions = [reverse("open_notification", args=[notice.pk]), reverse("read_all_notifications")]
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.owner)
        for url in actions:
            self.assertEqual(self.client.get(url).status_code, 405)
            self.assertEqual(csrf_client.post(url).status_code, 403)
        self.client.logout()
        for url in [reverse("notifications"), *actions]:
            self.assertEqual(self.client.get(url).status_code, 302)

    def test_hidden_comments_and_posts_disappear_from_inbox_and_counter(self):
        comment = self.comment()
        notice = Notification.objects.get()
        comment.deleted = True
        comment.save()
        self.assertEqual(self.inbox().context["unread_notification_count"], 0)
        self.assertNotContains(self.inbox(), comment.content)
        self.assertEqual(self.client.post(reverse("open_notification", args=[notice.pk])).status_code, 404)
        comment.deleted = False
        comment.save()
        self.post.deleted = True
        self.post.save()
        self.assertEqual(self.inbox().context["unread_notification_count"], 0)
        self.assertNotContains(self.inbox(), self.post.title)

    def test_nsfw_content_respects_current_opt_in_including_counter(self):
        parent = self.comment()
        self.post.is_nsfw = True
        self.post.save()
        self.comment(author=self.third, parent_comment=parent)
        self.client.force_login(self.reader)
        self.assertNotContains(self.inbox(), self.post.title)
        self.assertEqual(self.inbox().context["unread_notification_count"], 0)
        SafetyStatus.objects.update_or_create(user=self.reader, defaults={"show_nsfw": True})
        self.assertContains(self.inbox(), self.post.title)
        self.assertEqual(self.inbox().context["unread_notification_count"], 1)

    def test_deleted_or_story_content_does_not_generate_notifications(self):
        self.comment(deleted=True)
        self.post.post_type = Post.PostType.TRACE
        self.post.save()
        self.comment()
        self.assertFalse(Notification.objects.exists())

    def test_transaction_rollback_does_not_leave_notification(self):
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                self.comment()
                raise RuntimeError("Attachment failed")
        self.assertFalse(Notification.objects.exists())

    def test_pagination_preserves_old_notifications(self):
        for _ in range(27):
            self.comment()
        first = self.inbox()
        second = self.inbox(page=2)
        self.assertEqual(len(first.context["notification_page"]), 25)
        self.assertEqual(len(second.context["notification_page"]), 2)
        self.assertEqual(first.context["unread_notification_count"], 27)
        self.assertEqual(len(self.inbox(page="invalid").context["notification_page"]), 25)

    def test_header_preview_shows_only_six_recent_visible_notifications(self):
        SavedPost.objects.create(user=self.third, post=self.post)
        for _ in range(8):
            self.comment()
        hidden = self.comment()
        hidden.removed_reason = "spam"
        hidden.save(update_fields=["removed_reason"])

        response = self.inbox(preview=1)
        expected = list(Notification.objects.filter(recipient=self.owner).exclude(comment=hidden)[:6])
        self.assertEqual(response.context["notifications"], expected)
        self.assertContains(response, 'class="notification-item__open"', count=6)
        self.assertContains(response, self.post.title)
        self.assertContains(response, 'data-count="8"')
        self.assertNotContains(response, 'class="notification-toolbar"')
        self.assertNotContains(response, hidden.content)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertFalse(Notification.objects.filter(recipient=self.owner, read_at__isnull=False).exists())

    def test_header_preview_requires_login_and_has_an_empty_state(self):
        self.assertContains(self.inbox(preview=1, lang="en"), "No notifications")
        self.client.logout()
        self.assertEqual(self.inbox(preview=1).status_code, 302)

    def test_deleted_account_clears_received_and_sent_notifications(self):
        self.comment()
        Follow.objects.create(follower=self.owner, following=self.third)
        delete_account(self.owner)
        self.assertFalse(Notification.objects.exists())

    def test_untrusted_content_is_escaped(self):
        self.reader.profile.display_name = '<img src=x onerror="alert(1)">'
        self.reader.profile.save()
        self.comment()
        self.assertNotContains(self.inbox(), '<img src=x onerror="alert(1)">')
        self.assertContains(self.inbox(), '&lt;img')

    def test_german_labels_and_header_counter(self):
        self.comment()
        response = self.inbox(lang="de")
        self.assertContains(response, "hat deinen Blog kommentiert.")
        self.assertContains(response, "Alle als gelesen markieren")
        self.assertContains(response, 'class="notification-link"')
        self.assertContains(response, "Ungelesen")

    def test_removal_reason_and_inactive_actor_hide_notification(self):
        comment = self.comment()
        comment.removed_reason = "spam"
        comment.save()
        self.assertEqual(self.inbox().context["unread_notification_count"], 0)
        comment.removed_reason = ""
        comment.save()
        self.reader.is_active = False
        self.reader.save()
        self.assertEqual(self.inbox().context["unread_notification_count"], 0)

    def test_inbox_is_not_cached(self):
        response = self.inbox()
        self.assertIn("no-store", response["Cache-Control"])
