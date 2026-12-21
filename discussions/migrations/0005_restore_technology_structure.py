from django.db import migrations


TECHNOLOGY_DESCRIPTION = (
    "Software, hardware, cybersecurity, digital platforms, infrastructure, and the internet."
)

TECHNOLOGY_SUBCATEGORIES = [
    ("Software", "Software development, tools, infrastructure, open source, and engineering practice."),
    ("Cybersecurity", "Security research, vulnerabilities, privacy, abuse prevention, and disclosure."),
    ("Hardware", "Devices, chips, servers, networks, and physical computing infrastructure."),
    ("Internet & Platforms", "Search, social platforms, protocols, governance, and platform power."),
    ("Digital Society", "Technology's effect on culture, institutions, labor, rights, and public life."),
]

LEGACY_CHILD_TARGETS = {
    "gaming-news": "Digital Society",
    "minecraft": "Software",
    "esports": "Digital Society",
    "competitive-games": "Digital Society",
    "game-development": "Software",
    "mods-and-modding": "Software",
    "servers-and-communities": "Internet & Platforms",
    "exploits-and-anti-cheat": "Cybersecurity",
    "speedrunning": "Digital Society",
    "strategy-and-guides": "Digital Society",
    "hardware-and-performance": "Hardware",
    "game-industry": "Digital Society",
    "indie-games": "Software",
    "streaming-and-creators": "Internet & Platforms",
    "mobile-gaming": "Hardware",
    "retro-gaming": "Digital Society",
    "vr-and-ar-gaming": "Hardware",
    "game-preservation": "Digital Society",
}

RESTORED_POST_TITLE = "Cybersecurity policy needs more useful disclosure incentives"
RESTORED_POST_CONTENT = (
    "Security researchers, software vendors, and governments often agree that responsible disclosure matters, "
    "but the incentives still push many findings into silence or private markets. Better policy should protect "
    "good-faith reporting without giving vendors indefinite control over public knowledge."
)
RESTORED_COMMENT_CONTENT = (
    "Disclosure windows should account for exploit containment, but the timeline cannot be indefinite."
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


def merge_parent_categories(Category, Post):
    technology = Category.objects.filter(slug="technology", parent__isnull=True).first()
    gaming = Category.objects.filter(slug="gaming", parent__isnull=True).first()

    if technology and gaming and technology.pk != gaming.pk:
        Post.objects.filter(category=gaming).update(category=technology)
        Category.objects.filter(parent=gaming).update(parent=technology)
        gaming.delete()
        parent = technology
    else:
        parent = technology or gaming

    if parent is None:
        parent = Category.objects.create(
            name="Technology",
            slug="technology",
            description=TECHNOLOGY_DESCRIPTION,
            sort_order=3,
        )
    else:
        parent.name = "Technology"
        parent.slug = "technology"
        parent.description = TECHNOLOGY_DESCRIPTION
        parent.sort_order = 3
        parent.parent = None
        parent.save(update_fields=["name", "slug", "description", "sort_order", "parent"])

    return parent


def upsert_child(Category, Post, parent, name, description, sort_order):
    slug = slugify_name(name)
    matches = list(Category.objects.filter(slug=slug).order_by("id"))

    if matches:
        child = matches[0]
        for duplicate in matches[1:]:
            Post.objects.filter(category=duplicate).update(category=parent)
            Post.objects.filter(subcategory=duplicate).update(subcategory=child)
            Category.objects.filter(parent=duplicate).update(parent=parent)
            duplicate.delete()
    else:
        child = Category.objects.create(
            name=name,
            slug=slug,
            description=description,
            parent=parent,
            sort_order=sort_order,
        )

    child.name = name
    child.slug = slug
    child.description = description
    child.parent = parent
    child.sort_order = sort_order
    child.save(update_fields=["name", "slug", "description", "parent", "sort_order"])
    return child


def restore_technology_structure(apps, schema_editor):
    Category = apps.get_model("discussions", "Category")
    Comment = apps.get_model("discussions", "Comment")
    Post = apps.get_model("discussions", "Post")
    Profile = apps.get_model("discussions", "Profile")
    Tag = apps.get_model("discussions", "Tag")

    technology = merge_parent_categories(Category, Post)
    target_children = {}

    for sort_order, (name, description) in enumerate(TECHNOLOGY_SUBCATEGORIES, start=1):
        target_children[name] = upsert_child(Category, Post, technology, name, description, sort_order)

    target_slugs = {child.slug for child in target_children.values()}
    for child in list(Category.objects.filter(parent=technology).exclude(slug__in=target_slugs)):
        target_name = LEGACY_CHILD_TARGETS.get(child.slug, "Digital Society")
        target = target_children[target_name]
        Post.objects.filter(category=child).update(category=technology)
        Post.objects.filter(subcategory=child).update(subcategory=target)
        Category.objects.filter(parent=child).update(parent=technology)
        child.delete()

    cybersecurity = target_children["Cybersecurity"]
    restored_post = (
        Post.objects.filter(title="Competitive games need clear exploit disclosure rules").first()
        or Post.objects.filter(slug="competitive-games-need-clear-exploit-disclosure-rules").first()
        or Post.objects.filter(title=RESTORED_POST_TITLE).first()
    )

    if restored_post:
        restored_post.title = RESTORED_POST_TITLE
        restored_post.slug = unique_post_slug(Post, slugify_name(RESTORED_POST_TITLE), restored_post.pk)
        restored_post.content = RESTORED_POST_CONTENT
        restored_post.category = technology
        restored_post.subcategory = cybersecurity
        restored_post.post_type = "analysis"
        restored_post.save(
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
        for tag_name in ["Cybersecurity", "Regulation", "Software"]:
            tag, _ = Tag.objects.update_or_create(
                slug=slugify_name(tag_name),
                defaults={"name": tag_name},
            )
            tags.append(tag)
        restored_post.tags.set(tags)

        Comment.objects.filter(post=restored_post).update(content=RESTORED_COMMENT_CONTENT)

    Tag.objects.filter(name__in=["Gaming", "Exploits", "Anti-Cheat", "Minecraft"], posts__isnull=True).delete()
    Profile.objects.filter(user__username="anbloq_editor").update(
        bio="Curates early discussions across politics, business, technology, and AI."
    )


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0004_comment_deleted_comment_edited_post_deleted_and_more"),
    ]

    operations = [
        migrations.RunPython(restore_technology_structure, migrations.RunPython.noop),
    ]
