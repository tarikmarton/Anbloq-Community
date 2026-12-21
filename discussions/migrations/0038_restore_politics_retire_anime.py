from django.db import migrations


POLITICS_DESCRIPTION = (
    "International politics, elections, regulation, political systems, and geopolitical analysis."
)

POLITICS_SUBCATEGORIES = [
    (
        "global-politics",
        "Global Politics",
        "International political discussion, geopolitics, and global power structures.",
    ),
    (
        "europe--eu",
        "Europe / EU",
        "European Union politics, institutions, parties, regulation, and regional power shifts.",
    ),
    (
        "united-states",
        "United States",
        "United States elections, law, parties, institutions, and foreign policy.",
    ),
    (
        "asia-pacific",
        "Asia-Pacific",
        "Asia-Pacific geopolitics, elections, trade, security, and regional institutions.",
    ),
    (
        "middle-east-and-africa",
        "Middle East & Africa",
        "Political systems, conflicts, governance, and international influence across both regions.",
    ),
    (
        "elections-and-parties",
        "Elections & Parties",
        "Elections, parties, campaigns, coalitions, and democratic participation.",
    ),
    (
        "law-and-regulation",
        "Law & Regulation",
        "Legislation, courts, regulation, rights, and public institutions.",
    ),
    (
        "political-theory-and-ideologies",
        "Political Theory & Ideologies",
        "Ideology, democracy, state power, political philosophy, and institutional theory.",
    ),
]

ACTIVE_CATEGORY_ORDER = {
    "politics": 1,
    "gaming": 2,
    "movies-and-tv": 3,
    "internet": 4,
    "horror": 5,
    "technology": 6,
}

LEGACY_CATEGORY_ORDER = {
    "politics": 1,
    "gaming": 2,
    "anime": 3,
    "movies-and-tv": 4,
    "internet": 5,
    "horror": 6,
    "technology": 7,
}


def restore_politics_and_retire_anime(apps, schema_editor):
    Category = apps.get_model("discussions", "Category")

    politics, _ = Category.objects.update_or_create(
        slug="politics",
        defaults={
            "name": "Politics",
            "description": POLITICS_DESCRIPTION,
            "parent": None,
            "sort_order": 1,
            "is_active": True,
        },
    )

    for sort_order, (slug, name, description) in enumerate(
        POLITICS_SUBCATEGORIES,
        start=1,
    ):
        Category.objects.update_or_create(
            slug=slug,
            defaults={
                "name": name,
                "description": description,
                "parent": politics,
                "sort_order": sort_order,
                "is_active": True,
            },
        )

    anime = Category.objects.filter(slug="anime", parent__isnull=True).first()
    if anime:
        anime.children.update(is_active=False)
        anime.is_active = False
        anime.save(update_fields=["is_active"])

    for slug, sort_order in ACTIVE_CATEGORY_ORDER.items():
        Category.objects.filter(slug=slug, parent__isnull=True).update(
            sort_order=sort_order
        )


def restore_culture_and_anime(apps, schema_editor):
    Category = apps.get_model("discussions", "Category")

    Category.objects.filter(slug="politics", parent__isnull=True).update(
        name="Culture",
        description="Culture, art, literature, heritage, identity, and the traces they leave.",
    )

    anime = Category.objects.filter(slug="anime", parent__isnull=True).first()
    if anime:
        anime.is_active = True
        anime.save(update_fields=["is_active"])
        anime.children.update(is_active=True)

    for slug, sort_order in LEGACY_CATEGORY_ORDER.items():
        Category.objects.filter(slug=slug, parent__isnull=True).update(
            sort_order=sort_order
        )


class Migration(migrations.Migration):
    dependencies = [
        ("discussions", "0037_reduce_gaming_sections_and_normalize_names"),
    ]

    operations = [
        migrations.RunPython(
            restore_politics_and_retire_anime,
            restore_culture_and_anime,
        ),
    ]
