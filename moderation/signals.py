from django.conf import settings
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import Report, SafetyStatus
from .notices import send_removal_statement, send_report_decision


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def ensure_user_safety_status(sender, instance, created, **kwargs):
    if created:
        SafetyStatus.objects.get_or_create(user=instance)


@receiver(pre_save, sender="discussions.Post")
@receiver(pre_save, sender="discussions.Comment")
def remember_previous_removal(sender, instance, **kwargs):
    previous = sender.objects.filter(pk=instance.pk).values("removed_reason").first() if instance.pk else None
    instance._previous_removed_reason = previous["removed_reason"] if previous else ""


@receiver(post_save, sender="discussions.Post")
@receiver(post_save, sender="discussions.Comment")
def notify_author_of_removal(sender, instance, created, **kwargs):
    if instance.removed_reason and not getattr(instance, "_previous_removed_reason", ""):
        kind = "post" if sender._meta.model_name == "post" else "comment"
        send_removal_statement(instance, kind)


@receiver(pre_save, sender=Report)
def remember_previous_report_status(sender, instance, **kwargs):
    previous = sender.objects.filter(pk=instance.pk).values("status").first() if instance.pk else None
    instance._previous_status = previous["status"] if previous else None


@receiver(post_save, sender=Report)
def notify_reporter_of_decision(sender, instance, created, **kwargs):
    decided = {Report.Status.ACTIONED, Report.Status.DISMISSED}
    if not created and instance.status in decided and instance._previous_status not in decided:
        send_report_decision(instance)
