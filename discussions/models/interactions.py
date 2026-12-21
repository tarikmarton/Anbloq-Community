from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from .content import Post


class SavedPost(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saved_post_relationships",
        verbose_name=_("user"),
    )
    post = models.ForeignKey(
        Post, on_delete=models.CASCADE, related_name="saved_by", verbose_name=_("post")
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("saved post")
        verbose_name_plural = _("saved posts")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "post"], name="unique_saved_post"),
        ]

    def __str__(self):
        return f"{self.user} saved {self.post}"
