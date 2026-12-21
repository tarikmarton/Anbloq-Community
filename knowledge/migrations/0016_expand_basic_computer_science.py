from importlib import import_module
from pathlib import Path

from django.db import migrations
from django.db.models import Q
from django.utils import timezone

from ._mathematics import LINK, link_prose, read_subject_areas, render_article

DATA = Path(__file__).parent / "data" / "basic_computer_science_expansion"
FORUM_SLUG = "basic-computer-science"
DESCRIPTION = (
    "Computer science from first programs and data structures to databases, "
    "networking, and numerical computing. Follow worked examples and links between related concepts."
)


def earlier_articles(areas):
    entries = ((area.slug, article.slug) for area in areas for article in area.articles)
    return {
        (group_slug, number): article_slug
        for number, (group_slug, article_slug) in enumerate(entries, 1)
    }


def read_bridges(data, old_keys, new_keys):
    links = {}
    for row in (data / "bridges.tsv").read_text(encoding="utf-8").splitlines():
        article, target, phrase = row.split("\t")
        if article not in old_keys or target not in new_keys or not phrase:
            raise ValueError(f"Invalid bridge {row!r}")
        links.setdefault(article, []).append((target, phrase))
    return links


def publish_expansion(apps, schema_editor, *, data=DATA, earlier=()):
    previous = import_module(".0015_basic_computer_science", __package__)
    slug_seed = import_module(".0010_basic_mathematics", __package__)
    database = schema_editor.connection.alias
    forums = apps.get_model("knowledge", "KnowledgeForum").objects.using(database)
    groups = apps.get_model("knowledge", "KnowledgeGroup").objects.using(database)
    topics = apps.get_model("knowledge", "KnowledgeTopic").objects.using(database)
    pages = apps.get_model("knowledge", "Page").objects.using(database)
    categories = apps.get_model("discussions", "Category").objects.using(database)

    forum = forums.get(slug=FORUM_SLUG)
    areas = read_subject_areas(data)
    old_areas = read_subject_areas(previous.DATA)
    prior_expansion = [area for directory in earlier for area in read_subject_areas(directory)]
    old_ids = earlier_articles([*old_areas, *prior_expansion])
    old_keys = set(old_ids.values())
    new_keys = {article.slug for area in areas for article in area.articles}
    if old_keys & new_keys:
        raise ValueError(f"Duplicate Basic Computer Science topics: {old_keys & new_keys!r}")
    if {area.slug for area in areas} & {area.slug for area in [*old_areas, *prior_expansion]}:
        raise ValueError("Duplicate Basic Computer Science subject areas")
    bridges = read_bridges(data, old_keys, new_keys)

    published = Q(published=True) & (Q(author__isnull=True) | Q(published_revision__status="approved"))
    editions = pages.filter(knowledge_topic__group__forum=forum, article_language="en")
    public_editions = editions.filter(published)
    targets, _ = previous.advanced_paths(pages.filter(published))
    targets.update(dict.fromkeys(old_keys, (None, "en")))
    for group, number, slug in public_editions.values_list(
        "knowledge_topic__group__slug", "knowledge_topic__number", "slug",
    ):
        if key := old_ids.get((group, number)):
            targets[key] = (slug, "en")

    existing_topics = set(topics.filter(group__forum=forum).values_list("group_id", "number"))
    curriculum = {}
    pending_topics = []
    number = len(old_ids)
    for position, area in enumerate(areas, len(prior_expansion) + 1):
        group, _ = groups.get_or_create(
            forum=forum, slug=area.slug, defaults={"title": area.title, "position": position},
        )
        for article in area.articles:
            number += 1
            identity = group.pk, number
            curriculum[identity] = article
            if identity not in existing_topics:
                pending_topics.append(topics.model(
                    group=group, number=number, title=article.title,
                    subjects=article.summary, difficulty=area.difficulty,
                ))
    topics.bulk_create(pending_topics, batch_size=100)

    existing_editions = set(editions.values_list("knowledge_topic_id", flat=True))
    public_slugs = dict(public_editions.values_list("knowledge_topic_id", "slug"))
    occupied = set(pages.filter(slug__startswith=f"{FORUM_SLUG}-").values_list("slug", flat=True))
    additions = []
    for topic in topics.filter(group__forum=forum).only("group", "number"):
        article = curriculum.get((topic.group_id, topic.number))
        if article is None:
            continue
        slug = public_slugs.get(topic.pk)
        if topic.pk not in existing_editions:
            slug = slug_seed.available_slug(f"{FORUM_SLUG}-{article.slug}", occupied)
            additions.append((topic, article, slug))
        targets[article.slug] = (slug, "en")

    for topic, article, slug in additions:
        related = {key for _, key in LINK.findall("\n".join(article.paragraphs))}
        if len(related) < 2 or article.slug in related or related - targets.keys():
            raise ValueError(f"Invalid article cross-references in {article.slug}: {related!r}")
    pages.bulk_create([
        pages.model(
            slug=slug, title=article.title, summary=article.summary, topic=forum.name,
            content_html=render_article(article, targets), article_language="en",
            knowledge_topic=topic, published=True, sort_order=2000 + topic.number,
        )
        for topic, article, slug in additions
    ], batch_size=100)

    # Put the introductory areas first while preserving established group identities and article URLs.
    for position, area in enumerate(old_areas, len(prior_expansion) + 1):
        groups.filter(forum=forum, slug=area.slug, position=position).update(position=len(areas) + position)
    forums.filter(pk=forum.pk, description=previous.DESCRIPTION).update(description=DESCRIPTION)
    categories.filter(pk=forum.discussion_category_id, description=previous.DESCRIPTION).update(
        description=DESCRIPTION,
    )

    now = timezone.now()
    bridge_pages = public_editions.filter(
        author_id__isnull=True, published_revision_id__isnull=True, wikipedia_title="",
        slug__in=[targets[key][0] for key in bridges if targets[key][0]],
    ).select_related("knowledge_topic__group")
    for page in bridge_pages:
        key = old_ids.get((page.knowledge_topic.group.slug, page.knowledge_topic.number))
        content = link_prose(page.content_html, bridges.get(key, ()), targets)
        if content != page.content_html:
            pages.filter(pk=page.pk, content_html=page.content_html).update(content_html=content, updated_at=now)


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0015_basic_computer_science")]
    operations = [
        # Keep published URLs available if the code is rolled back.
        migrations.RunPython(publish_expansion, migrations.RunPython.noop),
    ]
