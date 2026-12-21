from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType


def log_post_action(actor, post, action):
    """Keep the operator and action in the existing administration history."""
    LogEntry.objects.create(
        user=actor,
        content_type=ContentType.objects.get_for_model(post),
        object_id=str(post.pk),
        object_repr=str(post)[:200],
        action_flag=CHANGE,
        change_message=f"Moderation: {action}",
    )
