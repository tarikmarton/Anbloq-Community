from django.db import migrations, models
import django.db.models.deletion
from django.utils.text import slugify


DEFAULT_RULES = [
    {
        "name": "Daily Hacker News politics and AI sources",
        "source_slug": "hacker-news",
        "query": "politics, AI, regulation, platforms, cybersecurity",
        "search_terms": ["AI regulation", "election", "platform governance", "cybersecurity", "open source", "antitrust"],
        "category": "Technology",
        "tags": ["AI", "Regulation", "Platforms", "Cybersecurity"],
        "min_external_score": 15,
        "min_comment_count": 10,
        "daily_limit": 14,
        "lookback_days": 2,
    },
    {
        "name": "Daily Stack Exchange durable technical sources",
        "source_slug": "stack-exchange",
        "query": "security, software, machine learning, architecture",
        "search_terms": ["security", "machine-learning", "software-architecture", "python", "database"],
        "category": "Technology",
        "tags": ["Software", "Security", "AI", "Archive"],
        "min_external_score": 3,
        "min_comment_count": 1,
        "daily_limit": 6,
        "lookback_days": 7,
    },
]


def unique_tag_slug(Tag, name):
    base_slug = slugify(name) or "tag"
    slug = base_slug
    index = 2
    while Tag.objects.filter(slug=slug).exists():
        slug = f"{base_slug}-{index}"
        index += 1
    return slug


def get_or_create_tag(Tag, name):
    existing = Tag.objects.filter(name=name).first()
    if existing:
        return existing
    return Tag.objects.create(name=name, slug=unique_tag_slug(Tag, name))


def seed_default_import_rules(apps, schema_editor):
    ExternalSource = apps.get_model("discussions", "ExternalSource")
    ExternalImportRule = apps.get_model("discussions", "ExternalImportRule")
    Category = apps.get_model("discussions", "Category")
    Tag = apps.get_model("discussions", "Tag")

    for rule_data in DEFAULT_RULES:
        try:
            source = ExternalSource.objects.get(slug=rule_data["source_slug"])
        except ExternalSource.DoesNotExist:
            continue
        category = Category.objects.filter(name=rule_data["category"], parent__isnull=True).first()
        rule, _ = ExternalImportRule.objects.update_or_create(
            name=rule_data["name"],
            defaults={
                "source": source,
                "query": rule_data["query"],
                "search_terms": rule_data["search_terms"],
                "category": category,
                "min_external_score": rule_data["min_external_score"],
                "min_comment_count": rule_data["min_comment_count"],
                "daily_limit": rule_data["daily_limit"],
                "lookback_days": rule_data["lookback_days"],
                "active": True,
            },
        )
        tags = []
        for name in rule_data["tags"]:
            tags.append(get_or_create_tag(Tag, name))
        rule.tags.set(tags)


def remove_default_import_rules(apps, schema_editor):
    ExternalImportRule = apps.get_model("discussions", "ExternalImportRule")
    ExternalImportRule.objects.filter(name__in=[rule["name"] for rule in DEFAULT_RULES]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("discussions", "0015_external_sources"),
    ]

    operations = [
        migrations.CreateModel(
            name="ExternalImportRule",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120, unique=True, verbose_name="name")),
                ("query", models.CharField(blank=True, help_text="Human-readable search topic or platform query.", max_length=240, verbose_name="query")),
                ("search_terms", models.JSONField(blank=True, default=list, help_text="Terms used by the automatic source connector.", verbose_name="search terms")),
                ("min_external_score", models.PositiveIntegerField(default=20, verbose_name="minimum external score")),
                ("min_comment_count", models.PositiveIntegerField(default=5, verbose_name="minimum comment count")),
                ("daily_limit", models.PositiveSmallIntegerField(default=10, verbose_name="daily limit")),
                ("lookback_days", models.PositiveSmallIntegerField(default=2, verbose_name="lookback days")),
                ("active", models.BooleanField(default=True, verbose_name="active")),
                ("last_run_at", models.DateTimeField(blank=True, null=True, verbose_name="last run at")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created at")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="updated at")),
                ("category", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="external_import_rules", to="discussions.category", verbose_name="category")),
                ("source", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="import_rules", to="discussions.externalsource", verbose_name="source")),
                ("subcategory", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="external_subcategory_import_rules", to="discussions.category", verbose_name="subcategory")),
                ("tags", models.ManyToManyField(blank=True, related_name="external_import_rules", to="discussions.tag", verbose_name="tags")),
            ],
            options={
                "verbose_name": "external import rule",
                "verbose_name_plural": "external import rules",
                "ordering": ["source__name", "name"],
            },
        ),
        migrations.CreateModel(
            name="ExternalImportRun",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(choices=[("running", "Running"), ("success", "Success"), ("failed", "Failed")], default="running", max_length=16, verbose_name="status")),
                ("started_at", models.DateTimeField(auto_now_add=True, verbose_name="started at")),
                ("finished_at", models.DateTimeField(blank=True, null=True, verbose_name="finished at")),
                ("candidates_found", models.PositiveIntegerField(default=0, verbose_name="candidates found")),
                ("created_count", models.PositiveIntegerField(default=0, verbose_name="created count")),
                ("skipped_count", models.PositiveIntegerField(default=0, verbose_name="skipped count")),
                ("error_message", models.TextField(blank=True, verbose_name="error message")),
                ("rule", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="runs", to="discussions.externalimportrule", verbose_name="rule")),
            ],
            options={
                "verbose_name": "external import run",
                "verbose_name_plural": "external import runs",
                "ordering": ["-started_at"],
            },
        ),
        migrations.AddField(
            model_name="externalthread",
            name="archive_score",
            field=models.PositiveSmallIntegerField(default=0, verbose_name="archive score"),
        ),
        migrations.AddField(
            model_name="externalthread",
            name="external_comment_count",
            field=models.PositiveIntegerField(default=0, verbose_name="external comment count"),
        ),
        migrations.AddField(
            model_name="externalthread",
            name="external_last_activity_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="external last activity at"),
        ),
        migrations.AddField(
            model_name="externalthread",
            name="external_score",
            field=models.PositiveIntegerField(default=0, verbose_name="external score"),
        ),
        migrations.AddField(
            model_name="externalthread",
            name="import_rule",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="threads", to="discussions.externalimportrule", verbose_name="import rule"),
        ),
        migrations.AddField(
            model_name="externalthread",
            name="import_run",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="threads", to="discussions.externalimportrun", verbose_name="import run"),
        ),
        migrations.AddField(
            model_name="externalthread",
            name="last_checked_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="last checked at"),
        ),
        migrations.AddField(
            model_name="externalthread",
            name="matched_terms",
            field=models.JSONField(blank=True, default=list, verbose_name="matched terms"),
        ),
        migrations.AddField(
            model_name="externalthread",
            name="review_status",
            field=models.CharField(choices=[("approved", "Approved"), ("pending_review", "Pending review"), ("rejected", "Rejected"), ("archived_only", "Archived only")], default="approved", max_length=20, verbose_name="review status"),
        ),
        migrations.AddIndex(
            model_name="externalthread",
            index=models.Index(fields=["review_status", "archive_score"], name="ext_thread_review_idx"),
        ),
        migrations.RunPython(seed_default_import_rules, remove_default_import_rules),
    ]
