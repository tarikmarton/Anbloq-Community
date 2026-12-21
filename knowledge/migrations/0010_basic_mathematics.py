from django.db import migrations, models
from django.db.models import Q
from django.utils import timezone

from ._mathematics import advanced_links, link_prose, read_subject_areas, render_article

FORUM_NAME = "Basic Mathematics"
FORUM_SLUG = "basic-mathematics"
DESCRIPTION = (
    "University mathematics from linear algebra and analysis to Galois theory, "
    "geometry, and modular forms. Follow worked examples and proofs into the advanced topics."
)
ADVANCED_TOPICS = {
    1: "adv-langlands",
    2: "adv-geometric-langlands",
    3: "adv-p-adic-langlands",
    4: "adv-automorphic-forms",
    5: "adv-galois-representations",
    6: "adv-analytic-number-theory",
    7: "adv-iwasawa",
    8: "adv-transcendence",
    9: "adv-arithmetic-statistics",
    10: "adv-arithmetic-dynamics",
}


def available_slug(prefix, occupied):
    slug = prefix
    serial = 2
    while slug in occupied:
        slug = f"{prefix}-{serial}"
        serial += 1
    occupied.add(slug)
    return slug


def publish_mathematics(apps, schema_editor):
    database = schema_editor.connection.alias
    categories = apps.get_model("discussions", "Category").objects.using(database)
    forums = apps.get_model("knowledge", "KnowledgeForum").objects.using(database)
    groups = apps.get_model("knowledge", "KnowledgeGroup").objects.using(database)
    topics = apps.get_model("knowledge", "KnowledgeTopic").objects.using(database)
    pages = apps.get_model("knowledge", "Page").objects.using(database)

    category, _ = categories.get_or_create(
        slug=FORUM_SLUG,
        defaults={"name": FORUM_NAME, "description": DESCRIPTION, "sort_order": 101},
    )
    forum, _ = forums.get_or_create(
        slug=FORUM_SLUG,
        defaults={
            "name": FORUM_NAME, "description": DESCRIPTION, "language": "en",
            "discussion_category": category,
        },
    )

    curriculum = {}
    number = 0
    for position, area in enumerate(read_subject_areas(), 1):
        group, _ = groups.get_or_create(
            forum=forum, slug=area.slug, defaults={"title": area.title, "position": position}
        )
        existing = dict(topics.filter(group=group).values_list("number", "pk"))
        new_topics = []
        for article in area.articles:
            number += 1
            if number not in existing:
                new_topics.append(topics.model(
                    group=group, number=number, title=article.title,
                    subjects=article.summary, difficulty=area.difficulty,
                ))
            curriculum[group.pk, number] = article
        topics.bulk_create(new_topics)

    advanced_pages = {
        (page.knowledge_topic.number, page.article_language): page
        for page in pages.filter(
            knowledge_topic__group__forum__slug="advanced-mathematics",
            knowledge_topic__number__in=ADVANCED_TOPICS,
            article_language__in=("en", "de"), published=True,
        ).filter(Q(author__isnull=True) | Q(published_revision__status="approved"))
        .select_related("knowledge_topic")
    }
    targets = {
        key: (page.slug if (page := advanced_pages.get((topic_number, "en"))) else None, "en")
        for topic_number, key in ADVANCED_TOPICS.items()
    }
    occupied = set(pages.filter(slug__startswith=f"{FORUM_SLUG}-").values_list("slug", flat=True))
    existing_pages = dict(pages.filter(
        knowledge_topic__group__forum=forum, article_language="en",
    ).values_list("knowledge_topic_id", "slug"))
    additions = []
    for topic in topics.filter(group__forum=forum):
        article = curriculum.get((topic.group_id, topic.number))
        if article is None:
            continue
        slug = existing_pages.get(topic.pk)
        if slug is None:
            slug = available_slug(f"{FORUM_SLUG}-{article.slug}", occupied)
            additions.append((topic, slug, article))
        targets[article.slug] = (slug, "en")

    pages.bulk_create([
        pages.model(
            slug=slug, title=article.title, topic=FORUM_NAME, summary=article.summary,
            content_html=render_article(article, targets), article_language="en",
            knowledge_topic=topic, published=True, sort_order=1000 + topic.number,
        )
        for topic, slug, article in additions
    ], batch_size=100)

    for edition, links in advanced_links().items():
        page = advanced_pages.get(edition)
        if page is None or page.author_id or page.published_revision_id or page.wikipedia_title:
            continue
        content = link_prose(page.content_html, links, targets)
        if content != page.content_html:
            pages.filter(pk=page.pk, content_html=page.content_html).update(
                content_html=content, updated_at=timezone.now()
            )


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0009_article_editions")]
    operations = [
        migrations.AlterField(
            model_name="knowledgetopic",
            name="difficulty",
            field=models.CharField(
                choices=[
                    ("undergrad", "Undergraduate"), ("graduate", "Graduate"),
                    ("very_high", "Very high"), ("extreme", "Extreme"),
                ],
                max_length=10,
                verbose_name="difficulty",
            ),
        ),
        # Keep published articles archived during a schema rollback.
        migrations.RunPython(publish_mathematics, migrations.RunPython.noop),
    ]
