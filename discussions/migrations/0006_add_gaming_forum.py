from django.db import migrations


GAMING_DESCRIPTION = (
    "Games, esports, communities, modding, exploits, industry trends, and player culture."
)

GAMING_SUBCATEGORIES = [
    ("Gaming News", "Major releases, updates, events, and platform changes."),
    ("Minecraft", "Minecraft survival, servers, redstone, mods, maps, and creator projects."),
    ("Roblox", "Roblox experiences, creators, monetization, safety, and platform culture."),
    ("Esports", "Professional competition, teams, tournaments, formats, and results."),
    ("Competitive Games", "Ranked play, balancing, metas, matchmaking, and competitive integrity."),
    ("Game Development", "Design, engines, production, publishing, and technical craft."),
    ("Mods & Modding", "Mods, mod loaders, tools, custom content, and community projects."),
    ("Servers & Communities", "Game servers, Discord communities, clans, guilds, and moderation."),
    ("Exploits & Anti-Cheat", "Exploit disclosure, anti-cheat, abuse prevention, and fair play."),
    ("Speedrunning", "Routes, records, rule sets, glitches, and marathon events."),
    ("Strategy & Guides", "Builds, tactics, progression, walkthroughs, and advanced play."),
    ("Hardware & Performance", "PC builds, consoles, peripherals, settings, FPS, latency, and streaming setups."),
    ("PC Gaming", "PC game ecosystems, launchers, settings, mods, and platform debates."),
    ("Console Gaming", "Console platforms, exclusives, subscriptions, hardware cycles, and ecosystems."),
    ("Mobile Gaming", "Mobile releases, monetization, controls, and platform ecosystems."),
    ("Indie Games", "Independent games, small studios, funding, discovery, and launches."),
    ("Streaming & Creators", "Twitch, YouTube, creators, content strategy, and audience communities."),
    ("Retro Gaming", "Classic games, emulation, preservation, and older console communities."),
    ("VR & AR Gaming", "Virtual reality, augmented reality, immersive games, and hardware adoption."),
    ("Game Preservation", "Archiving, delisted games, servers, ROM access, and historical context."),
]


def slugify_name(name):
    return (
        name.lower()
        .replace("&", "and")
        .replace("/", " ")
        .replace("-", " ")
        .replace("  ", " ")
        .strip()
        .replace(" ", "-")
    )


def upsert_parent(Category):
    gaming, _ = Category.objects.get_or_create(
        slug="gaming",
        defaults={
            "name": "Gaming",
            "description": GAMING_DESCRIPTION,
            "sort_order": 4,
        },
    )
    gaming.name = "Gaming"
    gaming.description = GAMING_DESCRIPTION
    gaming.parent = None
    gaming.sort_order = 4
    gaming.save(update_fields=["name", "description", "parent", "sort_order"])
    return gaming


def upsert_child(Category, Post, parent, name, description, sort_order):
    slug = slugify_name(name)
    child, _ = Category.objects.get_or_create(
        slug=slug,
        defaults={
            "name": name,
            "description": description,
            "parent": parent,
            "sort_order": sort_order,
        },
    )
    child.name = name
    child.description = description
    child.parent = parent
    child.sort_order = sort_order
    child.save(update_fields=["name", "description", "parent", "sort_order"])
    Post.objects.filter(subcategory=child).update(category=parent)
    return child


def add_gaming_forum(apps, schema_editor):
    Category = apps.get_model("discussions", "Category")
    Post = apps.get_model("discussions", "Post")
    Profile = apps.get_model("discussions", "Profile")

    Category.objects.filter(slug="technology", parent__isnull=True).update(sort_order=3)
    Category.objects.filter(slug="artificial-intelligence", parent__isnull=True).update(sort_order=5)

    gaming = upsert_parent(Category)
    for sort_order, (name, description) in enumerate(GAMING_SUBCATEGORIES, start=1):
        upsert_child(Category, Post, gaming, name, description, sort_order)

    Profile.objects.filter(user__username="anbloq_editor").update(
        bio="Curates early discussions across politics, business, technology, gaming, and AI."
    )


class Migration(migrations.Migration):
    dependencies = [
        ("discussions", "0005_restore_technology_structure"),
    ]

    operations = [
        migrations.RunPython(add_gaming_forum, migrations.RunPython.noop),
    ]
