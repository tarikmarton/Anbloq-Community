from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


SOURCES = [
    {
        "name": "Bluesky",
        "slug": "bluesky",
        "homepage_url": "https://bsky.app/",
        "default_license_note": "Public source card. Avoid full-text mirroring unless usage rights are clear.",
        "default_import_method": "manual",
    },
    {
        "name": "Stack Exchange",
        "slug": "stack-exchange",
        "homepage_url": "https://stackexchange.com/",
        "default_license_note": "Content may be reusable with CC BY-SA attribution and license compliance.",
        "default_import_method": "manual",
    },
    {
        "name": "Mastodon",
        "slug": "mastodon",
        "homepage_url": "https://joinmastodon.org/",
        "default_license_note": "Federated public source card. Check instance and author terms before reuse.",
        "default_import_method": "manual",
    },
    {
        "name": "Lemmy",
        "slug": "lemmy",
        "homepage_url": "https://join-lemmy.org/",
        "default_license_note": "Federated public source card. Check instance license and rules before reuse.",
        "default_import_method": "manual",
    },
    {
        "name": "Hacker News",
        "slug": "hacker-news",
        "homepage_url": "https://news.ycombinator.com/",
        "default_license_note": "Link/reference source. Do not treat external comments as Anbloq comments.",
        "default_import_method": "manual",
    },
    {
        "name": "Reddit",
        "slug": "reddit",
        "homepage_url": "https://www.reddit.com/",
        "default_license_note": "Link-only by default. Full mirroring may require permission, especially for monetized use.",
        "default_import_method": "manual",
    },
]


def seed_external_sources(apps, schema_editor):
    ExternalSource = apps.get_model("discussions", "ExternalSource")
    for source in SOURCES:
        ExternalSource.objects.update_or_create(
            slug=source["slug"],
            defaults={
                "name": source["name"],
                "homepage_url": source["homepage_url"],
                "default_license_note": source["default_license_note"],
                "default_import_method": source["default_import_method"],
                "active": True,
            },
        )


def remove_external_sources(apps, schema_editor):
    ExternalSource = apps.get_model("discussions", "ExternalSource")
    ExternalSource.objects.filter(slug__in=[source["slug"] for source in SOURCES]).delete()


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("discussions", "0014_page_wikipedia_import_version"),
    ]

    operations = [
        migrations.CreateModel(
            name="ExternalSource",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=80, unique=True, verbose_name="name")),
                ("slug", models.SlugField(blank=True, max_length=100, unique=True, verbose_name="slug")),
                ("homepage_url", models.URLField(blank=True, max_length=500, verbose_name="homepage URL")),
                ("default_license_note", models.CharField(blank=True, max_length=240, verbose_name="default license note")),
                (
                    "default_import_method",
                    models.CharField(
                        choices=[("manual", "Manual"), ("api", "API"), ("embed", "Embed")],
                        default="manual",
                        max_length=16,
                        verbose_name="default import method",
                    ),
                ),
                ("active", models.BooleanField(default=True, verbose_name="active")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created at")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="updated at")),
            ],
            options={
                "verbose_name": "external source",
                "verbose_name_plural": "external sources",
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="ExternalThread",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("platform", models.CharField(max_length=80, verbose_name="platform")),
                ("external_id", models.CharField(blank=True, max_length=255, verbose_name="external ID")),
                ("author_handle", models.CharField(blank=True, max_length=120, verbose_name="author handle")),
                ("source_url", models.URLField(max_length=700, unique=True, verbose_name="source URL")),
                ("title", models.CharField(max_length=240, verbose_name="title")),
                ("short_excerpt", models.TextField(blank=True, verbose_name="short excerpt")),
                ("published_at", models.DateTimeField(blank=True, null=True, verbose_name="published at")),
                ("last_seen_at", models.DateTimeField(blank=True, null=True, verbose_name="last seen at")),
                (
                    "status",
                    models.CharField(
                        choices=[("available", "Available"), ("deleted", "Deleted"), ("removed", "Removed"), ("private", "Private")],
                        default="available",
                        max_length=16,
                        verbose_name="status",
                    ),
                ),
                ("license_note", models.CharField(blank=True, max_length=240, verbose_name="license note")),
                (
                    "import_method",
                    models.CharField(
                        choices=[("manual", "Manual"), ("api", "API"), ("embed", "Embed")],
                        default="manual",
                        max_length=16,
                        verbose_name="import method",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created at")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="updated at")),
                (
                    "category",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="external_threads",
                        to="discussions.category",
                        verbose_name="category",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="external_threads",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="created by",
                    ),
                ),
                (
                    "discussion_post",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="external_source_thread",
                        to="discussions.post",
                        verbose_name="discussion post",
                    ),
                ),
                (
                    "source",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="threads",
                        to="discussions.externalsource",
                        verbose_name="source",
                    ),
                ),
                (
                    "subcategory",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="external_subcategory_threads",
                        to="discussions.category",
                        verbose_name="subcategory",
                    ),
                ),
                ("tags", models.ManyToManyField(blank=True, related_name="external_threads", to="discussions.tag", verbose_name="tags")),
            ],
            options={
                "verbose_name": "external thread",
                "verbose_name_plural": "external threads",
                "ordering": ["-published_at", "-created_at"],
            },
        ),
        migrations.CreateModel(
            name="ExternalCommentReference",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("external_id", models.CharField(blank=True, max_length=255, verbose_name="external ID")),
                ("parent_external_id", models.CharField(blank=True, max_length=255, verbose_name="parent external ID")),
                ("author_handle", models.CharField(blank=True, max_length=120, verbose_name="author handle")),
                ("short_excerpt", models.TextField(blank=True, verbose_name="short excerpt")),
                ("source_url", models.URLField(blank=True, max_length=700, verbose_name="source URL")),
                ("published_at", models.DateTimeField(blank=True, null=True, verbose_name="published at")),
                (
                    "status",
                    models.CharField(
                        choices=[("available", "Available"), ("deleted", "Deleted"), ("removed", "Removed"), ("private", "Private")],
                        default="available",
                        max_length=16,
                        verbose_name="status",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created at")),
                (
                    "thread",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="comment_references",
                        to="discussions.externalthread",
                        verbose_name="thread",
                    ),
                ),
            ],
            options={
                "verbose_name": "external comment reference",
                "verbose_name_plural": "external comment references",
                "ordering": ["published_at", "created_at"],
            },
        ),
        migrations.AddIndex(
            model_name="externalthread",
            index=models.Index(fields=["platform", "external_id"], name="ext_thread_platform_idx"),
        ),
        migrations.AddIndex(
            model_name="externalthread",
            index=models.Index(fields=["status", "last_seen_at"], name="ext_thread_status_idx"),
        ),
        migrations.AddConstraint(
            model_name="externalthread",
            constraint=models.UniqueConstraint(
                condition=~models.Q(external_id=""),
                fields=("platform", "external_id"),
                name="unique_external_thread_platform_id",
            ),
        ),
        migrations.RunPython(seed_external_sources, remove_external_sources),
    ]
