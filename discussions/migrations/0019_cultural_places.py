from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0018_alter_profile_theme_preference"),
        ("discussions", "0018_mediaarchivecollection_mediaarchivecollectionitem_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CulturalPlace",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=140, verbose_name="title")),
                ("slug", models.SlugField(blank=True, max_length=170, unique=True, verbose_name="slug")),
                ("summary", models.CharField(max_length=260, verbose_name="summary")),
                ("description", models.TextField(verbose_name="description")),
                (
                    "place_type",
                    models.CharField(
                        choices=[
                            ("historical_sight", "Historical Sight"),
                            ("cultural_stay", "Cultural Stay"),
                            ("virtual_museum", "Virtual Museum"),
                            ("artistic_room", "Artistic Room"),
                            ("real_reconstruction", "Real Reconstruction"),
                            ("fantasy_place", "Fantasy Place"),
                            ("community_spot", "Community Spot"),
                        ],
                        default="historical_sight",
                        max_length=32,
                        verbose_name="place type",
                    ),
                ),
                (
                    "review_status",
                    models.CharField(
                        choices=[
                            ("published", "Published"),
                            ("curated", "Curated"),
                            ("needs_review", "Needs review"),
                            ("archived", "Archived"),
                        ],
                        default="published",
                        max_length=20,
                        verbose_name="review status",
                    ),
                ),
                ("region", models.CharField(blank=True, max_length=120, verbose_name="region")),
                ("era", models.CharField(blank=True, max_length=120, verbose_name="era")),
                ("design_notes", models.TextField(blank=True, verbose_name="design notes")),
                ("image_url", models.URLField(blank=True, max_length=500, verbose_name="image URL")),
                ("audio_url", models.URLField(blank=True, max_length=500, verbose_name="audio URL")),
                ("source_url", models.URLField(blank=True, max_length=500, verbose_name="source URL")),
                (
                    "map_x",
                    models.DecimalField(
                        decimal_places=2,
                        default=50,
                        help_text="Horizontal position on the Anbloq map from 0 to 100.",
                        max_digits=5,
                        validators=[MinValueValidator(0), MaxValueValidator(100)],
                        verbose_name="map X position",
                    ),
                ),
                (
                    "map_y",
                    models.DecimalField(
                        decimal_places=2,
                        default=50,
                        help_text="Vertical position on the Anbloq map from 0 to 100.",
                        max_digits=5,
                        validators=[MinValueValidator(0), MaxValueValidator(100)],
                        verbose_name="map Y position",
                    ),
                ),
                ("entry_count", models.PositiveIntegerField(default=0, verbose_name="entry count")),
                ("saved_count", models.PositiveIntegerField(default=0, verbose_name="saved count")),
                ("published", models.BooleanField(default=True, verbose_name="published")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created at")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="updated at")),
                (
                    "creator",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="cultural_places",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="creator",
                    ),
                ),
                (
                    "tags",
                    models.ManyToManyField(
                        blank=True,
                        related_name="cultural_places",
                        to="discussions.tag",
                        verbose_name="tags",
                    ),
                ),
            ],
            options={
                "verbose_name": "cultural place",
                "verbose_name_plural": "cultural places",
                "ordering": ["-created_at"],
            },
        ),
        migrations.AddIndex(
            model_name="culturalplace",
            index=models.Index(fields=["place_type", "published"], name="place_type_published_idx"),
        ),
        migrations.AddIndex(
            model_name="culturalplace",
            index=models.Index(fields=["review_status", "created_at"], name="place_review_created_idx"),
        ),
    ]
