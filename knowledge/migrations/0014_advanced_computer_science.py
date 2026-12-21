from collections import defaultdict
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path

from django.db import migrations
from django.db.models import Q

from ._mathematics import Article, read_subject_areas, render_article

DATA = Path(__file__).parent / "data" / "advanced_computer_science"
FORUM_NAME = "Advanced Computer Science"
FORUM_SLUG = "advanced-computer-science"
DESCRIPTION = (
    "Research-level computer science across complexity, verification, cryptography, systems, "
    "machine learning, and robotics. Articles develop the theory through examples and proofs."
)
DESCRIPTION_DE = (
    "Forschungsnahe Informatik von Komplexitätstheorie und Verifikation über Kryptographie und "
    "verteilte Systeme bis zu maschinellem Lernen und Robotik. Mit Rechnungen, Beweisen und Quellen."
)
LANGUAGES = ("en", "de")


@dataclass(frozen=True)
class Topic:
    number: int
    difficulty: str
    subjects: str
    subjects_de: str
    articles: dict[str, Article]


@dataclass
class Area:
    slug: str
    title: str
    title_de: str
    topics: list[Topic] = field(default_factory=list)


def load_catalogue():
    manuscripts = {}
    for language in LANGUAGES:
        for area in read_subject_areas(DATA / language, references_file=DATA / "references.tsv"):
            for article in area.articles:
                manuscripts[language, area.slug, article.slug] = article
    areas = []
    numbers = []
    for line in (DATA / "outline.tsv").read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            areas.append(Area(*line[2:].split("\t")))
            continue
        number, slug, title, title_de, subjects, subjects_de, difficulty = line.split("\t")
        area = areas[-1]
        articles = {code: manuscripts.pop((code, area.slug, slug)) for code in LANGUAGES}
        if (articles["en"].title, articles["de"].title) != (title, title_de):
            raise ValueError(f"Manuscript titles for topic {number} differ from the outline")
        number = int(number)
        numbers.append(number)
        area.topics.append(Topic(number, difficulty, subjects, subjects_de, articles))
    if manuscripts or len(areas) != 10 or numbers != list(range(1, 101)):
        raise ValueError("The computer science manuscripts must cover all 100 topics in both editions")
    return areas


def mathematics_paths(public):
    advanced_seed = import_module(".0011_complete_advanced_mathematics", __package__)
    keys = {identity: f"math-{article.slug}" for identity, article in advanced_seed.load_articles().items()}
    paths = {key: {} for key in keys.values()}
    for group, number, language, slug in public.filter(
        knowledge_topic__group__forum__slug=advanced_seed.FORUM_SLUG,
        article_language__in=LANGUAGES,
    ).values_list(
        "knowledge_topic__group__slug", "knowledge_topic__number", "article_language", "slug"
    ):
        key = keys.get((group, number))
        if key:
            paths[key][language] = slug
    return paths


def publish_computer_science(apps, schema_editor):
    slug_seed = import_module(".0010_basic_mathematics", __package__)
    database = schema_editor.connection.alias
    categories = apps.get_model("discussions", "Category").objects.using(database)
    forums = apps.get_model("knowledge", "KnowledgeForum").objects.using(database)
    groups = apps.get_model("knowledge", "KnowledgeGroup").objects.using(database)
    topics = apps.get_model("knowledge", "KnowledgeTopic").objects.using(database)
    pages = apps.get_model("knowledge", "Page").objects.using(database)
    areas = load_catalogue()
    category, _ = categories.get_or_create(
        slug=FORUM_SLUG,
        defaults={"name": FORUM_NAME, "description": DESCRIPTION, "sort_order": 102},
    )
    forum, _ = forums.get_or_create(
        slug=FORUM_SLUG,
        defaults={
            "name": FORUM_NAME, "description": DESCRIPTION, "description_de": DESCRIPTION_DE,
            "language": "en", "discussion_category": category,
        },
    )
    forum_updates = {}
    if forum.discussion_category_id is None:
        forum_updates["discussion_category_id"] = category.pk
    if not forum.description_de:
        forum_updates["description_de"] = DESCRIPTION_DE
    if forum_updates:
        forums.filter(pk=forum.pk).update(**forum_updates)

    existing_topics = set(topics.filter(group__forum=forum).values_list("group_id", "number"))
    curriculum = {}
    missing_topics = []
    for position, area in enumerate(areas, start=1):
        group, _ = groups.get_or_create(
            forum=forum, slug=area.slug,
            defaults={"title": area.title, "title_de": area.title_de, "position": position},
        )
        for spec in area.topics:
            key = group.pk, spec.number
            curriculum[key] = spec
            if key not in existing_topics:
                missing_topics.append(topics.model(
                    group=group, number=spec.number, difficulty=spec.difficulty,
                    title=spec.articles["en"].title, title_de=spec.articles["de"].title,
                    subjects=spec.subjects, subjects_de=spec.subjects_de,
                ))
    topics.bulk_create(missing_topics)

    forum_pages = pages.filter(knowledge_topic__group__forum=forum, article_language__in=LANGUAGES)
    existing = set(forum_pages.values_list("knowledge_topic_id", "article_language"))
    visible = Q(published=True) & (Q(author__isnull=True) | Q(published_revision__status="approved"))
    public_editions = defaultdict(dict)
    for topic_id, language, slug in forum_pages.filter(visible).values_list(
        "knowledge_topic_id", "article_language", "slug"
    ):
        public_editions[topic_id][language] = slug
    occupied = set(pages.filter(slug__startswith=f"{FORUM_SLUG}-").values_list("slug", flat=True))
    paths = mathematics_paths(pages.filter(visible))
    paths.update({f"cs-{spec.articles['en'].slug}": {} for spec in curriculum.values()})
    additions = []
    for topic in topics.filter(group__forum=forum).only("group", "number"):
        spec = curriculum.get((topic.group_id, topic.number))
        if spec is None:
            continue
        editions = public_editions[topic.pk]
        for language, article in spec.articles.items():
            if (topic.pk, language) not in existing:
                suffix = "" if language == "en" else f"-{language}"
                slug = slug_seed.available_slug(f"{FORUM_SLUG}-{article.slug}{suffix}", occupied)
                editions[language] = slug
                additions.append((topic, language, slug, article))
        paths[f"cs-{spec.articles['en'].slug}"] = editions

    targets = {
        code: {
            key: (editions[code], code) if code in editions else (editions.get("en"), "en")
            for key, editions in paths.items()
        }
        for code in LANGUAGES
    }
    pages.bulk_create([
        pages.model(
            slug=slug, title=article.title, summary=article.summary, topic=FORUM_NAME,
            content_html=render_article(article, targets[language]), article_language=language,
            knowledge_topic=topic, published=True, sort_order=topic.number,
        )
        for topic, language, slug, article in additions
    ], batch_size=50)


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0013_compact_percolation_formula")]
    operations = [
        # Keep public URLs and discussions during a code rollback.
        migrations.RunPython(publish_computer_science, migrations.RunPython.noop),
    ]
