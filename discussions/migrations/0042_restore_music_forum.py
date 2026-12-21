from django.db import migrations


MUSIC_DESCRIPTION = (
    "Artists, releases, genres, scenes, live performance, production, and music history."
)

MUSIC_SECTIONS = [
    (
        "music-news",
        "Music News",
        "Releases, announcements, tours, festivals, labels, and industry developments.",
    ),
    (
        "artists-and-releases",
        "Artists & Releases",
        "Artists, albums, singles, discographies, and critical discussion.",
    ),
    (
        "genres-and-scenes",
        "Genres & Scenes",
        "Genres, local scenes, movements, subcultures, and their lasting influence.",
    ),
    (
        "live-music",
        "Live Music",
        "Concerts, festivals, touring, venues, performances, and live recordings.",
    ),
    (
        "production-and-technology",
        "Production & Technology",
        "Recording, mixing, mastering, instruments, formats, and music technology.",
    ),
    (
        "music-history-and-preservation",
        "Music History & Preservation",
        "Music history, lost recordings, reissues, archives, and preservation.",
    ),
]


def restore_music_forum(apps, schema_editor):
    Category = apps.get_model("discussions", "Category")

    music, _ = Category.objects.update_or_create(
        slug="music",
        defaults={
            "name": "Music",
            "description": MUSIC_DESCRIPTION,
            "parent": None,
            "sort_order": 7,
            "is_active": True,
        },
    )

    active_child_slugs = {slug for slug, _name, _description in MUSIC_SECTIONS}
    Category.objects.filter(parent=music).exclude(
        slug__in=active_child_slugs
    ).update(is_active=False)

    for sort_order, (slug, name, description) in enumerate(MUSIC_SECTIONS, 1):
        Category.objects.update_or_create(
            slug=slug,
            defaults={
                "name": name,
                "description": description,
                "parent": music,
                "sort_order": sort_order,
                "is_active": True,
            },
        )


def retire_music_forum(apps, schema_editor):
    Category = apps.get_model("discussions", "Category")
    music = Category.objects.filter(slug="music", parent__isnull=True).first()
    if music:
        music.children.update(is_active=False)
        music.is_active = False
        music.save(update_fields=["is_active"])


class Migration(migrations.Migration):
    dependencies = [("discussions", "0041_trace_views")]

    operations = [
        migrations.RunPython(restore_music_forum, retire_music_forum),
    ]
