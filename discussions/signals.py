from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Comment, CommentImage, Post, PostImage


@receiver(post_delete, sender=PostImage)
def delete_post_image_files(sender, instance, **kwargs):
    for field_name in ("image", "thumbnail"):
        stored_file = getattr(instance, field_name)
        if stored_file:
            stored_file.delete(save=False)


@receiver(post_save, sender=Post)
def remove_images_from_deleted_post(sender, instance, **kwargs):
    if instance.deleted:
        for post_image in instance.images.all():
            post_image.delete()
        for image in CommentImage.objects.filter(comment__post=instance):
            image.delete()


@receiver(post_delete, sender=CommentImage)
def delete_comment_image_file(sender, instance, **kwargs):
    if instance.image:
        instance.image.delete(save=False)


@receiver(post_save, sender=Comment)
def remove_images_from_deleted_comment(sender, instance, **kwargs):
    if instance.deleted:
        for image in instance.images.all():
            image.delete()
