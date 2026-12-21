from importlib import import_module
from pathlib import Path

from django.db import migrations
from django.db.models import Q
from django.utils import timezone

from ._mathematics import Article, LINK, link_prose, read_subject_areas, render_article

DATA = Path(__file__).parent / "data" / "basic_computer_science"
FORUM_NAME = "Basic Computer Science"
FORUM_SLUG = "basic-computer-science"
DESCRIPTION = (
    "University-level computer science, from algorithm analysis and compilers to networked systems, "
    "machine learning, and robotics. Worked examples build toward Advanced Computer Science."
)


def read_advanced_links(basic_slugs):
    bridges = {}
    numbers = set()
    for line in (DATA / "advanced-links.tsv").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        number, english, german = line.split("\t")
        number = int(number)
        if number in numbers:
            raise ValueError(f"Duplicate cross-reference row for topic {number}")
        numbers.add(number)
        edition_targets = []
        for language, paragraph in (("en", english), ("de", german)):
            keys = {key for label, key in LINK.findall(paragraph)}
            if len(keys) < 2 or keys - basic_slugs:
                raise ValueError(f"Invalid cross-references for topic {number} ({language})")
            edition_targets.append(keys)
            bridges[number, language] = paragraph
        if edition_targets[0] != edition_targets[1]:
            raise ValueError(f"Cross-reference topics differ by language for topic {number}")
    if numbers != set(range(1, 101)):
        raise ValueError("Each Advanced Computer Science topic needs cross-references in both editions")
    return bridges


def add_basic_links(page, paragraph, targets):
    anchors = [(key, label) for label, key in LINK.findall(paragraph)]
    linked = link_prose(page.content_html, anchors, targets)
    missing = {
        key for key, label in anchors
        if (slug := targets[key][0]) and f'href="/pages/{slug}/"' not in linked
    }
    if not missing:
        return linked

    # Where the prose lacks a matching phrase, add the editor's explanation in the opening section.
    bridge_targets = {key: targets[key] if key in missing else (None, "en") for key, label in anchors}
    bridge = Article(page.slug, page.title, page.summary, [paragraph], ())
    rendered = render_article(bridge, bridge_targets)
    opening, heading, remainder = linked.partition("\n<h2>")
    return f"{opening}\n{rendered}{heading}{remainder}"


def advanced_paths(public_pages):
    seed = import_module(".0014_advanced_computer_science", __package__)
    keys = {
        (area.slug, topic.number): f"adv-{topic.articles['en'].slug}"
        for area in seed.load_catalogue() for topic in area.topics
    }
    targets = dict.fromkeys(keys.values(), (None, "en"))
    pages = public_pages.filter(knowledge_topic__group__forum__slug=seed.FORUM_SLUG)
    for group, number, slug in pages.filter(article_language="en").values_list(
        "knowledge_topic__group__slug", "knowledge_topic__number", "slug"
    ):
        if key := keys.get((group, number)):
            targets[key] = (slug, "en")
    return targets, pages


def publish_basic_computer_science(apps, schema_editor):
    slug_seed = import_module(".0010_basic_mathematics", __package__)
    database = schema_editor.connection.alias
    categories = apps.get_model("discussions", "Category").objects.using(database)
    forums = apps.get_model("knowledge", "KnowledgeForum").objects.using(database)
    groups = apps.get_model("knowledge", "KnowledgeGroup").objects.using(database)
    topics = apps.get_model("knowledge", "KnowledgeTopic").objects.using(database)
    pages = apps.get_model("knowledge", "Page").objects.using(database)

    areas = read_subject_areas(DATA)
    if len(areas) != 25 or any(len(area.articles) != 20 for area in areas):
        raise ValueError("Basic Computer Science needs twenty articles in each of its 25 subject areas")
    links = read_advanced_links({article.slug for area in areas for article in area.articles})

    category, _ = categories.get_or_create(
        slug=FORUM_SLUG, defaults={"name": FORUM_NAME, "description": DESCRIPTION, "sort_order": 103},
    )
    forum, _ = forums.get_or_create(
        slug=FORUM_SLUG,
        defaults={
            "name": FORUM_NAME, "description": DESCRIPTION, "language": "en",
            "discussion_category": category,
        },
    )
    if forum.discussion_category_id is None:
        forums.filter(pk=forum.pk).update(discussion_category=category)

    existing_topics = set(topics.filter(group__forum=forum).values_list("group_id", "number"))
    curriculum = {}
    missing_topics = []
    number = 0
    for position, area in enumerate(areas, 1):
        group, _ = groups.get_or_create(
            forum=forum, slug=area.slug, defaults={"title": area.title, "position": position},
        )
        for article in area.articles:
            number += 1
            identity = group.pk, number
            curriculum[identity] = article
            if identity not in existing_topics:
                missing_topics.append(topics.model(
                    group=group, number=number, title=article.title,
                    subjects=article.summary, difficulty=area.difficulty,
                ))
    topics.bulk_create(missing_topics)

    visible = Q(published=True) & (Q(author__isnull=True) | Q(published_revision__status="approved"))
    editions = pages.filter(knowledge_topic__group__forum=forum, article_language="en")
    existing_editions = set(editions.values_list("knowledge_topic_id", flat=True))
    public_editions = dict(editions.filter(visible).values_list("knowledge_topic_id", "slug"))
    occupied = set(pages.filter(slug__startswith=f"{FORUM_SLUG}-").values_list("slug", flat=True))
    targets, advanced_pages = advanced_paths(pages.filter(visible))
    additions = []
    for topic in topics.filter(group__forum=forum).only("group", "number"):
        article = curriculum.get((topic.group_id, topic.number))
        if article is None:
            continue
        slug = public_editions.get(topic.pk)
        if topic.pk not in existing_editions:
            slug = slug_seed.available_slug(f"{FORUM_SLUG}-{article.slug}", occupied)
            additions.append((topic, article, slug))
        targets[article.slug] = (slug, "en")

    pages.bulk_create([
        pages.model(
            slug=slug, title=article.title, summary=article.summary, topic=FORUM_NAME,
            content_html=render_article(article, targets), article_language="en",
            knowledge_topic=topic, published=True, sort_order=2000 + topic.number,
        )
        for topic, article, slug in additions
    ], batch_size=100)

    now = timezone.now()
    for page in advanced_pages.filter(
        article_language__in=("en", "de"), author_id__isnull=True,
        published_revision_id__isnull=True, wikipedia_title="",
    ).select_related("knowledge_topic"):
        paragraph = links.get((page.knowledge_topic.number, page.article_language))
        if paragraph is None:
            continue
        content = add_basic_links(page, paragraph, targets)
        if content != page.content_html:
            pages.filter(pk=page.pk, content_html=page.content_html).update(content_html=content, updated_at=now)


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0014_advanced_computer_science")]
    operations = [
        # Published knowledge pages keep their URLs across a rollback.
        migrations.RunPython(publish_basic_computer_science, migrations.RunPython.noop),
    ]
