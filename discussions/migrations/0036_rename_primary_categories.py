from django.db import migrations


CATEGORY_RENAMES = {
    "politics": {
        "name": "Kultur",
        "description": "Culture, art, literature, heritage, identity, and the traces they leave.",
    },
    "technology": {
        "name": "Musik",
        "description": "Artists, releases, genres, scenes, live performance, production, and music history.",
    },
}


LEGACY_CATEGORIES = {
    "politics": {
        "name": "Politics",
        "description": "International politics, elections, regulation, political systems, and geopolitical analysis.",
    },
    "technology": {
        "name": "Technology",
        "description": "Software, hardware, cybersecurity, digital platforms, infrastructure, and the internet.",
    },
}


def update_categories(apps, category_data):
    Category = apps.get_model("discussions", "Category")

    for slug, values in category_data.items():
        Category.objects.filter(slug=slug, parent__isnull=True).update(**values)


def rename_categories(apps, schema_editor):
    update_categories(apps, CATEGORY_RENAMES)


def restore_category_names(apps, schema_editor):
    update_categories(apps, LEGACY_CATEGORIES)


class Migration(migrations.Migration):
    dependencies = [
        ("discussions", "0035_entertainment_categories"),
    ]

    operations = [
        migrations.RunPython(rename_categories, restore_category_names),
    ]
