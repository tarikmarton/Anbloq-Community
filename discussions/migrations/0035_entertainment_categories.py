from django.db import migrations, models


CATEGORY_STRUCTURE = [
    (
        "anime",
        "Anime",
        "Anime series, manga, studios, fandom, criticism, and preservation.",
        [
            ("anime-news", "Anime News", "Releases, announcements, licensing, events, and industry updates."),
            ("anime-series", "Anime Series", "Episodes, seasons, adaptations, characters, and long-running series."),
            ("manga", "Manga", "Manga series, creators, publishing, translations, and adaptations."),
            ("studios-and-industry", "Studios & Industry", "Studios, production, labor, distribution, and the anime business."),
            ("fandom-and-culture", "Fandom & Culture", "Communities, conventions, fan works, criticism, and cultural impact."),
            ("anime-history-and-preservation", "Anime History & Preservation", "Older works, lost releases, restoration, fansubs, and archival access."),
        ],
    ),
    (
        "movies-and-tv",
        "Movies & TV",
        "Film, television, streaming, criticism, industry history, and screen preservation.",
        [
            ("movies", "Movies", "New releases, older films, directors, genres, and production."),
            ("television", "Television", "Series, seasons, episodes, networks, and long-running shows."),
            ("streaming", "Streaming", "Streaming services, catalogs, releases, licensing, and availability."),
            ("reviews-and-criticism", "Reviews & Criticism", "Reviews, interpretation, craft, canon, and critical debate."),
            ("film-and-tv-industry", "Film & TV Industry", "Studios, labor, distribution, box office, and production systems."),
            ("screen-history-and-preservation", "Screen History & Preservation", "Film and television history, restoration, lost media, and archival access."),
        ],
    ),
    (
        "internet",
        "Internet",
        "Internet culture, online communities, creators, platforms, memes, and digital history.",
        [
            ("internet-culture", "Internet Culture", "Online language, aesthetics, behavior, subcultures, and shared references."),
            ("online-communities", "Online Communities", "Forums, servers, niche communities, moderation, and community history."),
            ("creators-and-streaming", "Creators & Streaming", "Video creators, livestreaming, audiences, platforms, and creator culture."),
            ("social-platforms", "Social Platforms", "Social networks, platform shifts, governance, and user culture."),
            ("digital-history", "Digital History", "Old websites, vanished communities, web archives, and platform eras."),
            ("memes-and-viral-media", "Memes & Viral Media", "Memes, viral formats, remix culture, origin tracing, and preservation."),
        ],
    ),
    (
        "horror",
        "Horror",
        "Horror across film, games, literature, folklore, internet culture, and lost media.",
        [
            ("horror-film-and-tv", "Horror Film & TV", "Horror movies, series, directors, subgenres, and screen history."),
            ("horror-games", "Horror Games", "Horror games, interactive storytelling, atmosphere, and game history."),
            ("horror-literature-and-comics", "Horror Literature & Comics", "Books, short fiction, manga, comics, authors, and adaptations."),
            ("internet-horror", "Internet Horror", "Creepypasta, analog horror, ARGs, web series, and online folklore."),
            ("paranormal-and-folklore", "Paranormal & Folklore", "Ghost stories, urban legends, folklore, belief, and skeptical debate."),
            ("lost-media", "Lost Media", "Missing, obscure, altered, or rediscovered media and the traces around it."),
        ],
    ),
]


def restructure_categories(apps, schema_editor):
    Category = apps.get_model("discussions", "Category")

    for legacy_slug in ("business", "artificial-intelligence"):
        legacy = Category.objects.filter(
            slug=legacy_slug,
            parent__isnull=True,
        ).first()
        if legacy:
            Category.objects.filter(parent=legacy).update(is_active=False)
            legacy.is_active = False
            legacy.save(update_fields=["is_active"])

    established_order = {
        "politics": 1,
        "gaming": 2,
        "technology": 7,
    }
    for slug, sort_order in established_order.items():
        Category.objects.filter(slug=slug, parent__isnull=True).update(
            sort_order=sort_order,
            is_active=True,
        )

    Category.objects.filter(slug="internet-and-platforms").update(is_active=False)

    for parent_order, (slug, name, description, children) in enumerate(
        CATEGORY_STRUCTURE,
        start=3,
    ):
        parent, _ = Category.objects.update_or_create(
            slug=slug,
            defaults={
                "name": name,
                "description": description,
                "parent": None,
                "sort_order": parent_order,
                "is_active": True,
            },
        )
        for child_order, (child_slug, child_name, child_description) in enumerate(
            children,
            start=1,
        ):
            Category.objects.update_or_create(
                slug=child_slug,
                defaults={
                    "name": child_name,
                    "description": child_description,
                    "parent": parent,
                    "sort_order": child_order,
                    "is_active": True,
                },
            )


class Migration(migrations.Migration):
    dependencies = [
        ("discussions", "0034_postsource_library_entry"),
    ]

    operations = [
        migrations.AddField(
            model_name="category",
            name="is_active",
            field=models.BooleanField(default=True, verbose_name="active"),
        ),
        migrations.RunPython(
            restructure_categories,
            migrations.RunPython.noop,
        ),
    ]
