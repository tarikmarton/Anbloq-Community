from importlib import import_module
from pathlib import Path

from django.db import migrations
from django.db.models import Q

from ._mathematics import read_subject_areas, render_article

SEED_DIRECTORY = Path(__file__).parent / "data" / "advanced_mathematics" / "en"
FORUM_SLUG = "advanced-mathematics"
FORUM_NAME = "Advanced Mathematics"
FIRST_GROUP_SLUG = "zahlentheorie-und-langlands-programm"
DESCRIPTION = (
    "Research-level mathematics across number theory, geometry, topology, analysis, mathematical "
    "physics, logic, and probability. Read articles with proofs, examples, and references."
)
DESCRIPTION_DE = (
    "Forschungsnahe Mathematik von Zahlentheorie, Geometrie und Topologie über Analysis und "
    "mathematische Physik bis zu Logik und Wahrscheinlichkeit. Mit Beweisen, Beispielen und Quellen."
)


def load_articles():
    """Match manuscripts to the published outline instead of creating new topics."""
    outline = {}
    for line in (SEED_DIRECTORY / "outline.tsv").read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            section = line[2:].split("\t")[0]
            outline[section] = []
            continue
        number, title, _ = line.split("\t")
        if int(number) > 10:
            outline[section].append((int(number), title))

    articles = {}
    for area in read_subject_areas(SEED_DIRECTORY / "collection"):
        for article, (number, title) in zip(area.articles, outline[area.slug], strict=True):
            if article.title != title:
                raise ValueError(f"Manuscript for topic {number} does not match the outline: {article.title}")
            articles[area.slug, number] = article
    expected = {(section, number) for section, rows in outline.items() for number, _ in rows}
    if articles.keys() != expected:
        raise ValueError("Advanced Mathematics manuscripts do not cover the full outline")
    return articles


def publish_articles(apps, schema_editor):
    basic_seed = import_module(".0010_basic_mathematics", __package__)
    old_english_seed = import_module(".0008_publish_english_mathematics", __package__)
    old_german_seed = import_module(".0006_seed_advanced_mathematics", __package__)
    database = schema_editor.connection.alias
    categories = apps.get_model("discussions", "Category").objects.using(database)
    forums = apps.get_model("knowledge", "KnowledgeForum").objects.using(database)
    topics = apps.get_model("knowledge", "KnowledgeTopic").objects.using(database)
    pages = apps.get_model("knowledge", "Page").objects.using(database)
    public = pages.filter(article_language="en", published=True).filter(
        Q(author__isnull=True) | Q(published_revision__status="approved")
    )
    manuscripts = load_articles()
    forum = forums.get(slug=FORUM_SLUG)
    existing = set(pages.filter(
        knowledge_topic__group__forum=forum, article_language="en",
    ).values_list("knowledge_topic_id", flat=True))
    published = dict(public.filter(knowledge_topic__group__forum=forum).values_list(
        "knowledge_topic_id", "slug"
    ))
    occupied = set(pages.filter(slug__startswith=f"{FORUM_SLUG}-").values_list("slug", flat=True))

    basic_paths = {
        (group, number): slug
        for group, number, slug in public.filter(
            knowledge_topic__group__forum__slug=basic_seed.FORUM_SLUG,
        ).values_list("knowledge_topic__group__slug", "knowledge_topic__number", "slug")
    }
    targets = {}
    number = 0
    for area in read_subject_areas():
        for article in area.articles:
            number += 1
            targets[article.slug] = (basic_paths.get((area.slug, number)), "en")
    targets.update({key: (None, "en") for key in basic_seed.ADVANCED_TOPICS.values()})
    targets.update({f"adv-{article.slug}": (None, "en") for article in manuscripts.values()})

    additions = []
    for topic in topics.filter(group__forum=forum).select_related("group"):
        article = manuscripts.get((topic.group.slug, topic.number))
        if not article:
            key = basic_seed.ADVANCED_TOPICS.get(topic.number)
            if topic.group.slug == FIRST_GROUP_SLUG and key:
                targets[key] = (published.get(topic.pk), "en")
            continue
        slug = published.get(topic.pk)
        if topic.pk not in existing:
            slug = basic_seed.available_slug(f"{FORUM_SLUG}-{article.slug}", occupied)
            additions.append((topic, slug, article))
        targets[f"adv-{article.slug}"] = (slug, "en")

    pages.bulk_create([
        pages.model(
            slug=slug, title=article.title, topic=FORUM_NAME, summary=article.summary,
            content_html=render_article(article, targets), article_language="en",
            knowledge_topic=topic, published=True, sort_order=topic.number,
        )
        for topic, slug, article in additions
    ], batch_size=50)

    forums.filter(pk=forum.pk, description=old_english_seed.DESCRIPTION).update(description=DESCRIPTION)
    forums.filter(pk=forum.pk, description_de=old_german_seed.DESCRIPTION).update(description_de=DESCRIPTION_DE)
    categories.filter(pk=forum.discussion_category_id, description=old_english_seed.DESCRIPTION).update(
        description=DESCRIPTION
    )


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0010_basic_mathematics")]
    operations = [
        # Preserve durable article URLs even when rolling back the application code.
        migrations.RunPython(publish_articles, migrations.RunPython.noop),
    ]
