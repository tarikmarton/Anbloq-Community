from itertools import count
from pathlib import Path

from django.db import migrations

DATA = Path(__file__).parent / "data" / "advanced_mathematics"
FORUM_SLUG = "advanced-mathematics"
FORUM_NAME = "Advanced Mathematics"
DESCRIPTION = (
    "Ein Themenverzeichnis zur höheren Mathematik mit Fachartikeln, "
    "Rechenbeispielen und Diskussionen. Die ersten Artikel behandeln Zahlentheorie und Langlands."
)
ARTICLES = {
    1: (
        "langlands-programm",
        "Wie das Langlands-Programm Galois- und automorphe Darstellungen verbindet, "
        "erklärt an Frobenius, lokalen L-Faktoren und dem symmetrischen Quadrat.",
    ),
    2: (
        "geometrisches-langlands-programm",
        "Hecke-Eigengarben, duale Gruppen und die geometrische Satake-Äquivalenz "
        "führen von lokalen Änderungen an Bündeln zur globalen Langlands-Korrespondenz.",
    ),
    3: (
        "p-adisches-langlands-programm",
        "Wie Fontaine-Ringe und (φ, Γ)-Moduln p-adische Galois-Darstellungen "
        "erschließen und was Colmez’ Korrespondenz für GL₂(ℚₚ) leistet.",
    ),
    4: (
        "theorie-automorpher-formen",
        "Von holomorphen Modulformen und Maass-Formen zu Hecke-Eigenwerten, "
        "Euler-Produkten und den Funktionalgleichungen automorpher L-Funktionen.",
    ),
    5: (
        "galois-darstellungstheorie",
        "Frobenius-Spuren machen Galois-Darstellungen messbar. Kohomologie und "
        "Deformationsringe erklären, wie der Vergleich mit Hecke-Algebren gelingt.",
    ),
    6: (
        "analytische-zahlentheorie",
        "Die Riemannsche Zetafunktion, Dirichlet-L-Funktionen und Siebe "
        "erklären Primzahlverteilungen aus verschiedenen Blickwinkeln.",
    ),
    7: (
        "iwasawa-theorie",
        "Wie Klassengruppen und Selmergruppen in Zahlkörpertürmen wachsen und "
        "warum p-adische L-Funktionen ihre charakteristischen Ideale bestimmen.",
    ),
    8: (
        "transzendenztheorie-und-diophantische-approximation",
        "Roths Satz, Bakers lineare Formen in Logarithmen und Perioden "
        "zeigen, welche Zahlen zu gut approximierbar sind und wie man Lösungen beschränkt.",
    ),
    9: (
        "arithmetische-statistik",
        "Cohen-Lenstra-Heuristiken, 3-Torsion in Klassengruppen und "
        "kubische Zahlkörper zeigen, wie man arithmetische Familien statistisch untersucht.",
    ),
    10: (
        "arithmetische-dynamik",
        "Rationale Abbildungen, kanonische Höhen und Northcotts Satz "
        "erklären, wann ein Orbit endlich ist und welche Fragen offenbleiben.",
    ),
}


def editorial_page(pages, number, title):
    filename, summary = ARTICLES[number]
    slug = f"{FORUM_SLUG}-{filename}"
    content = (DATA / f"{filename}.html").read_text(encoding="utf-8")
    for suffix in count(1):
        candidate = slug if suffix == 1 else f"{slug}-{suffix}"
        page, created = pages.get_or_create(
            slug=candidate,
            defaults={
                "title": title,
                "topic": FORUM_NAME,
                "summary": summary,
                "content_html": content,
                "article_language": "de",
                "published": True,
                "sort_order": number,
            },
        )
        if created or (
            page.topic == FORUM_NAME
            and page.title == title
            and page.article_language == "de"
            and not page.author_id
            and not page.wikipedia_title
        ):
            return page


def seed_advanced_mathematics(apps, schema_editor):
    database = schema_editor.connection.alias
    categories = apps.get_model("discussions", "Category").objects.using(database)
    forums = apps.get_model("knowledge", "KnowledgeForum").objects.using(database)
    groups = apps.get_model("knowledge", "KnowledgeGroup").objects.using(database)
    topics = apps.get_model("knowledge", "KnowledgeTopic").objects.using(database)
    pages = apps.get_model("knowledge", "Page").objects.using(database)

    category, _created = categories.get_or_create(
        slug=FORUM_SLUG,
        defaults={"name": FORUM_NAME, "description": DESCRIPTION, "sort_order": 100},
    )
    forum, _created = forums.get_or_create(
        slug=FORUM_SLUG,
        defaults={
            "name": FORUM_NAME,
            "description": DESCRIPTION,
            "language": "de",
            "discussion_category": category,
        },
    )
    positions = count(1)
    for row in (DATA / "outline.tsv").read_text(encoding="utf-8").splitlines():
        if row.startswith("# "):
            slug, title = row[2:].split("\t")
            group, _created = groups.get_or_create(
                forum=forum, slug=slug, defaults={"title": title, "position": next(positions)}
            )
            continue
        raw_number, title, subjects, difficulty = row.split("\t")
        number = int(raw_number)
        article = editorial_page(pages, number, title) if number in ARTICLES else None
        topics.get_or_create(
            group=group,
            number=number,
            defaults={
                "title": title,
                "subjects": subjects,
                "difficulty": {"Extrem": "extreme", "Sehr hoch": "very_high"}[difficulty],
                "article": article,
            },
        )


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0005_knowledge_forums")]
    operations = [migrations.RunPython(seed_advanced_mathematics, migrations.RunPython.noop)]
