from collections import defaultdict
from importlib import import_module

from django.db import migrations
from django.db.models import Q

from ._mathematics import read_subject_areas, render_article

ENGLISH = import_module(".0011_complete_advanced_mathematics", __package__)
BASIC = import_module(".0010_basic_mathematics", __package__)
GERMAN_DIRECTORY = ENGLISH.SEED_DIRECTORY.parent
REFERENCES = ENGLISH.SEED_DIRECTORY / "collection" / "references.tsv"
GERMAN_TITLES = {
    92: "Regularitätsstrukturen",
    93: "Theorie rauer Pfade",
}


def load_translations(english_articles):
    outline = defaultdict(list)
    original_titles = {}
    for line in (GERMAN_DIRECTORY / "outline.tsv").read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            section = line[2:].split("\t")[0]
            continue
        raw_number, title, _, _ = line.split("\t")
        number = int(raw_number)
        if (section, number) in english_articles:
            outline[section].append((number, GERMAN_TITLES.get(number, title)))
            original_titles[section, number] = title

    translations = {}
    for area in read_subject_areas(GERMAN_DIRECTORY / "collection", references_file=REFERENCES):
        for article, (number, title) in zip(area.articles, outline[area.slug], strict=True):
            if article.title != title:
                raise ValueError(f"German manuscript for topic {number} has an unexpected title: {article.title}")
            translations[area.slug, number] = article
    if translations.keys() != english_articles.keys():
        raise ValueError("German manuscripts must cover every topic published in migration 0011")
    return translations, original_titles


def publish_german_articles(apps, schema_editor):
    database = schema_editor.connection.alias
    forums = apps.get_model("knowledge", "KnowledgeForum").objects.using(database)
    topics = apps.get_model("knowledge", "KnowledgeTopic").objects.using(database)
    pages = apps.get_model("knowledge", "Page").objects.using(database)
    forum = forums.get(slug=ENGLISH.FORUM_SLUG)
    english_articles = ENGLISH.load_articles()
    translations, original_titles = load_translations(english_articles)

    forum_pages = pages.filter(knowledge_topic__group__forum=forum)
    german_topics = set(forum_pages.filter(article_language="de").values_list("knowledge_topic_id", flat=True))
    occupied = set(pages.filter(slug__startswith=f"{forum.slug}-").values_list("slug", flat=True))
    public = pages.filter(published=True).filter(
        Q(author__isnull=True) | Q(published_revision__status="approved")
    )
    public_editions = defaultdict(dict)
    for topic_id, language, slug in public.filter(
        knowledge_topic__group__forum=forum, article_language__in=("en", "de"),
    ).values_list("knowledge_topic_id", "article_language", "slug"):
        public_editions[topic_id][language] = slug

    basic_paths = {
        (group, number): slug
        for group, number, slug in public.filter(
            knowledge_topic__group__forum__slug=BASIC.FORUM_SLUG, article_language="en",
        ).values_list("knowledge_topic__group__slug", "knowledge_topic__number", "slug")
    }
    targets = {}
    number = 0
    for area in read_subject_areas():
        for article in area.articles:
            number += 1
            targets[article.slug] = (basic_paths.get((area.slug, number)), "en")

    advanced_links = {
        (ENGLISH.FIRST_GROUP_SLUG, number): key for number, key in BASIC.ADVANCED_TOPICS.items()
    }
    advanced_links.update({key: f"adv-{article.slug}" for key, article in english_articles.items()})
    targets.update({key: (None, "de") for key in advanced_links.values()})

    additions = []
    for topic in topics.filter(group__forum=forum).select_related("group"):
        identity = topic.group.slug, topic.number
        key = advanced_links.get(identity)
        if key is None:
            continue
        editions = public_editions[topic.pk]
        german_slug = editions.get("de")
        article = translations.get(identity)
        if article and topic.pk not in german_topics:
            german_slug = BASIC.available_slug(f"{forum.slug}-{article.slug}", occupied)
            additions.append((topic, german_slug, article))
        targets[key] = (german_slug, "de") if german_slug else (editions.get("en"), "en")

        if article and article.title != original_titles[identity]:
            topics.filter(pk=topic.pk, title_de=original_titles[identity]).update(title_de=article.title)

    pages.bulk_create([
        pages.model(
            slug=slug, title=article.title, topic=forum.name, summary=article.summary,
            content_html=render_article(article, targets), article_language="de",
            knowledge_topic=topic, published=True, sort_order=topic.number,
        )
        for topic, slug, article in additions
    ], batch_size=50)


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0011_complete_advanced_mathematics")]
    operations = [
        # Preserve durable article URLs even when rolling back the application code.
        migrations.RunPython(publish_german_articles, migrations.RunPython.noop),
    ]
