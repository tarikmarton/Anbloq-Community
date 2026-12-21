"""Self-service account deletion.

The user row is kept but deactivated and anonymised, because billing records
must be retained and public discussions stay readable in the archive. Every
other personal detail is removed. Public blogs and comments either remain under
a random placeholder name or are deleted, as the user chooses.
"""

import secrets

from django.db import transaction

from billing.models import Subscription
from discussions.models import Comment, Post, SavedPost, TraceView
from library.models import LibraryFile, LibraryFolder, LibrarySubscription
from premium_tools.models import PremiumNote, PremiumUpload
from sources.models import SourceLibraryEntry
from user_reviews.models import ReviewVote, UserReview

from .models import Follow, GitHubIdentity, GoogleIdentity, Notification, Profile, ProfileBadgePreference

DELETED_USERNAME_PREFIX = "deleted-"


def running_paid_subscriptions(user):
    """Subscriptions that would keep billing after the account is gone."""
    running = []
    subscription = Subscription.objects.filter(customer__user=user).first()
    if (
        subscription
        and subscription.status in Subscription.CHECKOUT_BLOCKING_STATUSES
        and not subscription.cancel_at_period_end
    ):
        running.append(subscription)
    library_subscription = LibrarySubscription.objects.filter(user=user).first()
    if (
        library_subscription
        and library_subscription.plan != LibrarySubscription.Plan.FREE
        and library_subscription.status in LibrarySubscription.CHECKOUT_BLOCKING_STATUSES
        and not library_subscription.cancel_at_period_end
    ):
        running.append(library_subscription)
    return running


def _anonymise_profile(profile):
    for image in (profile.profile_image_file, profile.banner_image_file):
        if image:
            image.delete(save=False)
    for field_name in (
        "display_name",
        "role",
        "bio",
        "profile_image",
        "banner_image",
        "profile_image_file",
        "banner_image_file",
        "location",
        "website",
        "accent_color",
        "premium_name_color",
        "theme_preference",
        "hidden_category_slugs",
        "email_verified_at",
    ):
        field = Profile._meta.get_field(field_name)
        setattr(profile, field_name, field.get_default())
    profile.save()


def delete_account(user, delete_content=False):
    with transaction.atomic():
        profile = Profile.objects.filter(user=user).first()
        if profile:
            _anonymise_profile(profile)
            ProfileBadgePreference.objects.filter(profile=profile).delete()

        GoogleIdentity.objects.filter(user=user).delete()
        GitHubIdentity.objects.filter(user=user).delete()
        Notification.objects.filter(recipient=user).delete()
        Notification.objects.filter(actor=user).delete()
        Follow.objects.filter(follower=user).delete()
        Follow.objects.filter(following=user).delete()
        SavedPost.objects.filter(user=user).delete()
        TraceView.objects.filter(viewer=user).delete()
        user.upvoted_posts.clear()
        user.downvoted_posts.clear()
        user.upvoted_comments.clear()
        user.downvoted_comments.clear()
        ReviewVote.objects.filter(voter=user).delete()
        SourceLibraryEntry.objects.filter(owner=user).delete()
        PremiumNote.objects.filter(user=user).delete()
        for upload in PremiumUpload.objects.filter(user=user):
            upload.file.delete(save=False)
            upload.delete()
        for library_file in LibraryFile.objects.filter(owner=user):
            library_file.delete()
        LibraryFolder.objects.filter(owner=user).delete()

        if delete_content:
            Post.objects.filter(author=user).update(deleted=True)
            Comment.objects.filter(author=user).update(deleted=True)
            UserReview.objects.filter(reviewer=user).delete()

        user.username = f"{DELETED_USERNAME_PREFIX}{secrets.token_hex(6)}"
        user.email = ""
        user.first_name = ""
        user.last_name = ""
        user.set_unusable_password()
        user.is_active = False
        user.save()
