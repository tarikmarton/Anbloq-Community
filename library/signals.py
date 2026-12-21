from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import LibraryFile


@receiver(post_delete, sender=LibraryFile)
def delete_private_file_after_commit(sender, instance, **kwargs):
    stored_name = instance.file.name if instance.file else ""
    owner_id = instance.owner_id

    def cleanup():
        if stored_name:
            instance.file.storage.delete(stored_name)
        if owner_id:
            from django.contrib.auth import get_user_model

            from .services import calculate_storage_usage

            user = get_user_model().objects.filter(pk=owner_id).first()
            if user:
                calculate_storage_usage(user)

    transaction.on_commit(cleanup)
