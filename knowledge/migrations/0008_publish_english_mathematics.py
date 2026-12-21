from itertools import count
from pathlib import Path

from django.db import migrations
from django.db.models import F

DATA = Path(__file__).parent / "data" / "advanced_mathematics" / "en"
FORUM_SLUG = "advanced-mathematics"
DESCRIPTION = (
    "Explore advanced mathematics through articles, worked examples, and discussions. "
    "The first editions cover number theory and the Langlands program."
)
ARTICLES = {
    1: (
        "langlands-program",
        "The Langlands program links automorphic and Galois representations. "
        "Work through Frobenius, local L-factors, and the symmetric square.",
    ),
    2: (
        "geometric-langlands-program",
        "Hecke eigensheaves, dual groups, and geometric Satake connect local bundle modifications "
        "to the global geometric Langlands correspondence.",
    ),
    3: (
        "p-adic-langlands-program",
        "Fontaine’s period rings and (φ, Γ)-modules describe p-adic Galois representations "
        "and lead to Colmez’s correspondence for GL₂(ℚₚ).",
    ),
    4: (
        "automorphic-forms",
        "From modular and Maass forms to Hecke eigenvalues, Euler products, "
        "functional equations, and Rankin–Selberg integrals.",
    ),
    5: (
        "galois-representation-theory",
        "Frobenius traces, Galois cohomology, and deformation rings explain how "
        "modularity lifting compares Galois representations with Hecke algebras.",
    ),
    6: (
        "analytic-number-theory",
        "See how the Riemann zeta function, Dirichlet L-functions, and sieve methods "
        "turn questions about primes into estimates and identities.",
    ),
    7: (
        "iwasawa-theory",
        "How class groups and Selmer groups grow in towers of number fields, "
        "and how p-adic L-functions determine their characteristic ideals.",
    ),
    8: (
        "transcendence-theory-and-diophantine-approximation",
        "Roth’s theorem, Baker’s linear forms in logarithms, and periods explain "
        "the limits of rational approximation and how to bound solutions.",
    ),
    9: (
        "arithmetic-statistics",
        "Cohen–Lenstra heuristics, 3-torsion in class groups, and the distribution "
        "of cubic fields show how arithmetic families are counted.",
    ),
    10: (
        "arithmetic-dynamics",
        "Rational maps, canonical heights, and Northcott’s theorem explain when "
        "orbits are finite. Includes a worked example and diagram.",
    ),
}


def _publish_english_article(pages, forum, topic, title):
    if pages.filter(knowledge_topic=topic, article_language="en").exists():
        return
    filename, summary = ARTICLES[topic.number]
    slug = f"{FORUM_SLUG}-{filename}"
    content = (DATA / f"{filename}.html").read_text(encoding="utf-8")
    for suffix in count(1):
        candidate = slug if suffix == 1 else f"{slug}-{suffix}"
        page, created = pages.get_or_create(
            slug=candidate,
            defaults={
                "title": title,
                "topic": forum.name,
                "summary": summary,
                "content_html": content,
                "article_language": "en",
                "knowledge_topic": topic,
                "published": True,
                "sort_order": topic.number,
            },
        )
        if created:
            return
        if (
            page.knowledge_topic_id is None
            and page.article_language == "en"
            and not page.author_id
            and not page.wikipedia_title
            and page.content_html == content
        ):
            pages.filter(pk=page.pk).update(knowledge_topic=topic)
            return


def publish_english(apps, schema_editor):
    database = schema_editor.connection.alias
    categories = apps.get_model("discussions", "Category").objects.using(database)
    forums = apps.get_model("knowledge", "KnowledgeForum").objects.using(database)
    groups = apps.get_model("knowledge", "KnowledgeGroup").objects.using(database)
    topics = apps.get_model("knowledge", "KnowledgeTopic").objects.using(database)
    pages = apps.get_model("knowledge", "Page").objects.using(database)

    for topic in topics.exclude(article=None).select_related("article", "group__forum").iterator():
        article = topic.article
        pages.filter(pk=article.pk).update(
            knowledge_topic_id=topic.pk,
            article_language=(
                article.article_language or article.wikipedia_language or topic.group.forum.language
            ),
        )

    forum = forums.get(slug=FORUM_SLUG)
    german_description = forum.description_de or forum.description
    forums.filter(pk=forum.pk).update(
        description=DESCRIPTION, description_de=german_description, language="en"
    )
    categories.filter(pk=forum.discussion_category_id, description=german_description).update(
        description=DESCRIPTION
    )
    for row in (DATA / "outline.tsv").read_text(encoding="utf-8").splitlines():
        if row.startswith("# "):
            slug, title = row[2:].split("\t")
            group = groups.get(forum=forum, slug=slug)
            groups.filter(pk=group.pk).update(title=title, title_de=group.title_de or group.title)
            continue
        number, title, subjects = row.split("\t")
        topic = topics.get(group=group, number=int(number))
        topics.filter(pk=topic.pk).update(
            title=title, title_de=topic.title_de or topic.title,
            subjects=subjects, subjects_de=topic.subjects_de or topic.subjects,
        )
        if topic.number in ARTICLES:
            _publish_english_article(pages, forum, topic, title)


def restore_german_catalogue(apps, schema_editor):
    database = schema_editor.connection.alias
    forum = apps.get_model("knowledge", "KnowledgeForum").objects.using(database).get(slug=FORUM_SLUG)
    groups = apps.get_model("knowledge", "KnowledgeGroup").objects.using(database)
    topics = apps.get_model("knowledge", "KnowledgeTopic").objects.using(database)
    categories = apps.get_model("discussions", "Category").objects.using(database)
    forum.description = forum.description_de
    forum.language = "de"
    forum.save(update_fields=["description", "language"])
    groups.filter(forum=forum).exclude(title_de="").update(title=F("title_de"))
    topics.filter(group__forum=forum).exclude(title_de="").update(
        title=F("title_de"), subjects=F("subjects_de")
    )
    categories.filter(pk=forum.discussion_category_id, description=DESCRIPTION).update(
        description=forum.description
    )
    # Previous versions kept the original link on the topic itself.
    # Published editions remain archived if the catalogue is rolled back.


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0007_multilingual_knowledge")]
    operations = [migrations.RunPython(publish_english, restore_german_catalogue)]
