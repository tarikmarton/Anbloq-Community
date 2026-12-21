from django.db import migrations


FORUMS = [
    (
        "politics",
        "Politics",
        "International politics, geopolitics, elections, law, institutions, and ideology.",
        [
            ("global-politics", "Global Politics"),
            ("europe--eu", "Europe / EU"),
            ("united-states", "United States"),
            ("asia-pacific", "Asia-Pacific"),
            ("middle-east-and-africa", "Middle East & Africa"),
            ("elections-and-parties", "Elections & Parties"),
            ("law-and-regulation", "Law & Regulation"),
            ("political-theory-and-ideologies", "Political Theory & Ideologies"),
        ],
    ),
    (
        "technology",
        "Technology",
        "Software, hardware, cybersecurity, infrastructure, and digital society.",
        [
            ("software", "Software"),
            ("cybersecurity", "Cybersecurity"),
            ("hardware", "Hardware"),
            ("digital-society", "Digital Society"),
        ],
    ),
    (
        "gaming",
        "Gaming",
        "Games, competitive scenes, communities, development, modding, and preservation.",
        [
            ("gaming-news", "Gaming News"),
            ("minecraft", "Minecraft"),
            ("roblox", "Roblox"),
            ("esports", "Esports"),
            ("competitive-games", "Competitive Games"),
            ("game-development", "Game Development"),
            ("mods-and-modding", "Mods & Modding"),
            ("servers-and-communities", "Servers & Communities"),
            ("exploits-and-anti-cheat", "Exploits & Anti-Cheat"),
            ("speedrunning", "Speedrunning"),
            ("strategy-and-guides", "Strategy & Guides"),
            ("hardware-and-performance", "Hardware & Performance"),
            ("pc-gaming", "PC Gaming"),
            ("console-gaming", "Console Gaming"),
            ("mobile-gaming", "Mobile Gaming"),
            ("indie-games", "Indie Games"),
            ("streaming-and-creators", "Streaming & Creators"),
            ("retro-gaming", "Retro Gaming"),
            ("vr-and-ar-gaming", "VR & AR Gaming"),
            ("game-preservation", "Game Preservation"),
        ],
    ),
    (
        "movies-and-tv",
        "Movies & TV",
        "Film, television, streaming, criticism, production history, and preservation.",
        [
            ("movies", "Movies"),
            ("television", "Television"),
            ("streaming", "Streaming"),
            ("reviews-and-criticism", "Reviews & Criticism"),
            ("film-and-tv-industry", "Film & TV Industry"),
            ("screen-history-and-preservation", "Screen History & Preservation"),
        ],
    ),
    (
        "internet",
        "Internet",
        "Online communities, creators, platforms, memes, and digital history.",
        [
            ("internet-culture", "Internet Culture"),
            ("online-communities", "Online Communities"),
            ("creators-and-streaming", "Creators & Streaming"),
            ("social-platforms", "Social Platforms"),
            ("digital-history", "Digital History"),
            ("memes-and-viral-media", "Memes & Viral Media"),
        ],
    ),
    (
        "horror",
        "Horror",
        "Horror across film, games, literature, folklore, internet culture, and lost media.",
        [
            ("horror-film-and-tv", "Horror Film & TV"),
            ("horror-games", "Horror Games"),
            ("horror-literature-and-comics", "Horror Literature & Comics"),
            ("internet-horror", "Internet Horror"),
            ("paranormal-and-folklore", "Paranormal & Folklore"),
            ("lost-media", "Lost Media"),
        ],
    ),
]


def apply_forum_structure(apps, schema_editor):
    Category = apps.get_model("discussions", "Category")
    active_parent_slugs = {slug for slug, _name, _description, _children in FORUMS}
    parent_order_by_slug = {
        "politics": 1,
        "gaming": 2,
        "movies-and-tv": 3,
        "internet": 4,
        "horror": 5,
        "technology": 6,
    }

    Category.objects.filter(parent__isnull=True).exclude(
        slug__in=active_parent_slugs
    ).update(is_active=False)

    for slug, name, description, children in FORUMS:
        parent, _ = Category.objects.update_or_create(
            slug=slug,
            defaults={
                "name": name,
                "description": description,
                "parent": None,
                "sort_order": parent_order_by_slug[slug],
                "is_active": True,
            },
        )
        active_child_slugs = {child_slug for child_slug, _child_name in children}
        Category.objects.filter(parent=parent).exclude(
            slug__in=active_child_slugs
        ).update(is_active=False)
        for child_order, (child_slug, child_name) in enumerate(children, 1):
            Category.objects.update_or_create(
                slug=child_slug,
                defaults={
                    "name": child_name,
                    "description": "",
                    "parent": parent,
                    "sort_order": child_order,
                    "is_active": True,
                },
            )


class Migration(migrations.Migration):
    dependencies = [("discussions", "0038_restore_politics_retire_anime")]

    operations = [
        migrations.RunPython(apply_forum_structure, migrations.RunPython.noop),
    ]
