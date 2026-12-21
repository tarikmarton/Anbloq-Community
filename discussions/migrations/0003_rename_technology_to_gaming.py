from django.db import migrations


GAMING_DESCRIPTION = (
    "Games, esports, communities, modding, exploits, industry trends, and player culture."
)

GAMING_SUBCATEGORIES = [
    ("Gaming News", "Major releases, updates, events, and platform changes."),
    ("Minecraft", "Minecraft survival, servers, redstone, mods, maps, and creator projects."),
    ("Esports", "Professional competition, teams, tournaments, formats, and results."),
    ("Competitive Games", "Ranked play, balancing, metas, matchmaking, and competitive integrity."),
    ("Game Development", "Design, engines, production, publishing, and technical craft."),
    ("Mods & Modding", "Mods, mod loaders, tools, custom content, and community projects."),
    ("Servers & Communities", "Game servers, Discord communities, clans, guilds, and moderation."),
    ("Exploits & Anti-Cheat", "Exploit disclosure, anti-cheat, abuse prevention, and fair play."),
    ("Speedrunning", "Routes, records, rule sets, glitches, and marathon events."),
    ("Strategy & Guides", "Builds, tactics, progression, walkthroughs, and advanced play."),
    ("Hardware & Performance", "PC builds, consoles, peripherals, settings, FPS, latency, and streaming setups."),
    ("Game Industry", "Studios, publishers, monetization, layoffs, acquisitions, and market shifts."),
    ("Indie Games", "Independent games, small studios, funding, discovery, and launches."),
    ("Streaming & Creators", "Twitch, YouTube, creators, content strategy, and audience communities."),
    ("Mobile Gaming", "Mobile releases, monetization, controls, and platform ecosystems."),
    ("Retro Gaming", "Classic games, emulation, preservation, and older console communities."),
    ("VR & AR Gaming", "Virtual reality, augmented reality, immersive games, and hardware adoption."),
    ("Game Preservation", "Archiving, delisted games, servers, ROM access, and historical context."),
]

LEGACY_SUBCATEGORY_RENAMES = {
    "software": "Game Development",
    "cybersecurity": "Exploits & Anti-Cheat",
    "hardware": "Hardware & Performance",
    "internet-and-platforms": "Servers & Communities",
    "digital-society": "Streaming & Creators",
}

UPDATED_POST_TITLE = "Competitive games need clear exploit disclosure rules"
UPDATED_POST_CONTENT = (
    "Major competitive games depend on fast, responsible exploit reporting, but players, "
    "researchers, and studios often disagree on where disclosure becomes abuse. Clearer "
    "rules could protect fair play without punishing legitimate security research."
)
UPDATED_COMMENT_CONTENT = (
    "Disclosure windows should account for exploit containment, but the rules cannot be vague."
)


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


def unique_post_slug(Post, base_slug, post_pk):
    slug = base_slug
    index = 2

    while Post.objects.filter(slug=slug).exclude(pk=post_pk).exists():
        slug = f"{base_slug}-{index}"
        index += 1

    return slug


def get_or_create_gaming_parent(Category, Post):
    technology = Category.objects.filter(slug="technology", parent__isnull=True).first()
    gaming = Category.objects.filter(slug="gaming", parent__isnull=True).first()

    if technology and gaming and technology.pk != gaming.pk:
        Post.objects.filter(category=technology).update(category=gaming)
        Category.objects.filter(parent=technology).update(parent=gaming)
        technology.delete()
        parent = gaming
    else:
        parent = technology or gaming

    if parent is None:
        parent = Category.objects.create(
            name="Gaming",
            slug="gaming",
            description=GAMING_DESCRIPTION,
            sort_order=3,
        )
    else:
        parent.name = "Gaming"
        parent.slug = "gaming"
        parent.description = GAMING_DESCRIPTION
        parent.sort_order = 3
        parent.parent = None
        parent.save(update_fields=["name", "slug", "description", "sort_order", "parent"])

    return parent


def upsert_subcategory(Category, Post, parent, name, description, sort_order, legacy_slug=None):
    target_slug = slugify_name(name)
    legacy = Category.objects.filter(slug=legacy_slug).first() if legacy_slug else None
    target = Category.objects.filter(slug=target_slug).first()

    if legacy and target and legacy.pk != target.pk:
        Post.objects.filter(category=legacy).update(category=parent)
        Post.objects.filter(subcategory=legacy).update(subcategory=target)
        legacy.delete()
        category = target
    elif legacy:
        category = legacy
    elif target:
        category = target
    else:
        category = Category.objects.create(
            name=name,
            slug=target_slug,
            description=description,
            parent=parent,
            sort_order=sort_order,
        )

    category.name = name
    category.slug = target_slug
    category.description = description
    category.parent = parent
    category.sort_order = sort_order
    category.save(update_fields=["name", "slug", "description", "parent", "sort_order"])
    return category


def migrate_technology_to_gaming(apps, schema_editor):
    Category = apps.get_model("discussions", "Category")
    Comment = apps.get_model("discussions", "Comment")
    Post = apps.get_model("discussions", "Post")
    Profile = apps.get_model("discussions", "Profile")
    Tag = apps.get_model("discussions", "Tag")

    gaming = get_or_create_gaming_parent(Category, Post)
    subcategories = {}

    for sort_order, (name, description) in enumerate(GAMING_SUBCATEGORIES, start=1):
        target_slug = slugify_name(name)
        legacy_slug = next(
            (legacy for legacy, target_name in LEGACY_SUBCATEGORY_RENAMES.items() if slugify_name(target_name) == target_slug),
            None,
        )
        subcategories[name] = upsert_subcategory(
            Category,
            Post,
            gaming,
            name,
            description,
            sort_order,
            legacy_slug=legacy_slug,
        )

    exploit_category = subcategories["Exploits & Anti-Cheat"]
    old_post = (
        Post.objects.filter(title="Cybersecurity policy needs more useful disclosure incentives").first()
        or Post.objects.filter(slug="cybersecurity-policy-needs-more-useful-disclosure-incentives").first()
    )

    if old_post:
        old_post.title = UPDATED_POST_TITLE
        old_post.slug = unique_post_slug(
            Post,
            slugify_name(UPDATED_POST_TITLE),
            old_post.pk,
        )
        old_post.content = UPDATED_POST_CONTENT
        old_post.category = gaming
        old_post.subcategory = exploit_category
        old_post.post_type = "discussion"
        old_post.save(
            update_fields=[
                "title",
                "slug",
                "content",
                "category",
                "subcategory",
                "post_type",
            ]
        )

        tags = []
        for tag_name in ["Gaming", "Exploits", "Anti-Cheat"]:
            tag, _ = Tag.objects.update_or_create(
                slug=slugify_name(tag_name),
                defaults={"name": tag_name},
            )
            tags.append(tag)
        old_post.tags.set(tags)

        Comment.objects.filter(
            post=old_post,
            content="Disclosure windows should account for exploit containment, but the timeline cannot be indefinite.",
        ).update(content=UPDATED_COMMENT_CONTENT)

    platform_post = Post.objects.filter(title="Global elections are becoming a platform governance issue").first()
    if platform_post:
        platforms_tag, _ = Tag.objects.update_or_create(
            slug="platforms",
            defaults={"name": "Platforms"},
        )
        updated_tags = list(platform_post.tags.exclude(name="Digital Society"))
        if platforms_tag not in updated_tags:
            updated_tags.append(platforms_tag)
        platform_post.tags.set(updated_tags)

    Tag.objects.filter(
        name__in=["Cybersecurity", "Digital Society", "Companies", "Regulation"],
        posts__isnull=True,
    ).delete()

    Profile.objects.filter(user__username="anbloq_editor").update(
        bio="Curates early discussions across politics, business, gaming, and AI."
    )


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0002_seed_categories"),
    ]

    operations = [
        migrations.RunPython(migrate_technology_to_gaming, migrations.RunPython.noop),
    ]
