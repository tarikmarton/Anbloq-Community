from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("discussions", "0050_post_link_previews"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RenameField(model_name="comment", old_name="likes", new_name="upvotes"),
        migrations.AlterField(
            model_name="comment",
            name="upvotes",
            field=models.ManyToManyField(
                blank=True, related_name="upvoted_comments", to=settings.AUTH_USER_MODEL, verbose_name="upvotes"
            ),
        ),
        migrations.AddField(
            model_name="comment",
            name="downvotes",
            field=models.ManyToManyField(
                blank=True, related_name="downvoted_comments", to=settings.AUTH_USER_MODEL, verbose_name="downvotes"
            ),
        ),
    ]
