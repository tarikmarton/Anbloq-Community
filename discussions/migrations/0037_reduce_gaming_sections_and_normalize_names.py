from django.db import migrations


ACTIVE_GAMING_SECTIONS = [
    "gaming-news",
    "competitive-games",
    "game-development",
    "mods-and-modding",
    "servers-and-communities",
    "hardware-and-performance",
    "game-preservation",
]


LEGACY_GAMING_ORDER = [
    "gaming-news",
    "minecraft",
    "roblox",
    "esports",
    "competitive-games",
    "game-development",
    "mods-and-modding",
    "servers-and-communities",
    "exploits-and-anti-cheat",
    "speedrunning",
    "strategy-and-guides",
    "hardware-and-performance",
    "pc-gaming",
    "console-gaming",
    "mobile-gaming",
    "indie-games",
    "streaming-and-creators",
    "retro-gaming",
    "vr-and-ar-gaming",
    "game-preservation",
]


def reduce_gaming_sections(apps, schema_editor):
    Category = apps.get_model("discussions", "Category")

    Category.objects.filter(slug="politics", parent__isnull=True).update(
        name="Culture"
    )
    Category.objects.filter(slug="technology", parent__isnull=True).update(
        name="Music"
    )

    gaming = Category.objects.filter(slug="gaming", parent__isnull=True).first()
    if not gaming:
        return

    gaming.children.exclude(slug__in=ACTIVE_GAMING_SECTIONS).update(is_active=False)
    for sort_order, slug in enumerate(ACTIVE_GAMING_SECTIONS, start=1):
        gaming.children.filter(slug=slug).update(
            is_active=True,
            sort_order=sort_order,
        )


def restore_gaming_sections(apps, schema_editor):
    Category = apps.get_model("discussions", "Category")

    Category.objects.filter(slug="politics", parent__isnull=True).update(
        name="Kultur"
    )
    Category.objects.filter(slug="technology", parent__isnull=True).update(
        name="Musik"
    )

    gaming = Category.objects.filter(slug="gaming", parent__isnull=True).first()
    if not gaming:
        return

    for sort_order, slug in enumerate(LEGACY_GAMING_ORDER, start=1):
        gaming.children.filter(slug=slug).update(
            is_active=True,
            sort_order=sort_order,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("discussions", "0036_rename_primary_categories"),
    ]

    operations = [
        migrations.RunPython(reduce_gaming_sections, restore_gaming_sections),
    ]
