from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from discussions.models import Comment, Post, SavedPost

from .models import Follow, Notification, Profile


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def ensure_user_profile(sender, instance, created, **kwargs):
    if created:
        role = (
            Profile.Role.MODERATOR
            if instance.is_staff and not instance.is_superuser else Profile.Role.MEMBER
        )
        Profile.objects.get_or_create(user=instance, defaults={"role": role})


@receiver(post_save, sender=Comment)
def notify_comment_participants(sender, instance, created, raw=False, **kwargs):
    if not created or raw or instance.deleted or instance.removed_reason:
        return
    post = instance.post
    if post.deleted or post.removed_reason or post.post_type == Post.PostType.TRACE:
        return

    # One entry per person and comment, prioritising a direct reply over a save.
    recipients = {
        user_id: Notification.Kind.SAVED
        for user_id in SavedPost.objects.filter(post=post, user__is_active=True)
        .values_list("user_id", flat=True)
    }
    if post.author.is_active:
        recipients[post.author_id] = Notification.Kind.COMMENT
    for target in (instance.quoted_comment, instance.parent_comment):
        if target and target.post_id == post.pk and not target.deleted and target.author.is_active:
            recipients[target.author_id] = Notification.Kind.REPLY
    recipients.pop(instance.author_id, None)
    Notification.objects.bulk_create([
        Notification(recipient_id=user_id, actor_id=instance.author_id, kind=kind,
                     post=post, comment=instance)
        for user_id, kind in recipients.items()
    ], ignore_conflicts=True)


@receiver(post_save, sender=Follow)
def notify_new_follower(sender, instance, created, raw=False, **kwargs):
    if created and not raw and instance.follower_id != instance.following_id and instance.following.is_active:
        Notification.objects.get_or_create(
            follow=instance,
            defaults={"recipient_id": instance.following_id,
                      "actor_id": instance.follower_id, "kind": Notification.Kind.FOLLOW},
        )
