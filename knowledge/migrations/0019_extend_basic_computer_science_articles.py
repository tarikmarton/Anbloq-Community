import re
from importlib import import_module
from pathlib import Path

from django.db import migrations
from django.db.models import Q
from django.utils import timezone

from ._mathematics import Article, CODE_BLOCK, LINK, read_subject_areas, render_article

DATA = Path(__file__).parent / "data" / "basic_computer_science_long_1"


def article_blocks(details):
    blocks = []
    start = 0
    for code in CODE_BLOCK.finditer(details):
        blocks.extend(re.split(r"\n[ \t]*\n", details[start:code.start()].strip()))
        blocks.append(code[0])
        start = code.end()
    blocks.extend(re.split(r"\n[ \t]*\n", details[start:].strip()))
    return [block for block in blocks if block]


def read_extensions(data, catalogue, targets):
    extensions = {}
    for path in sorted(data.glob("[0-9][0-9]-*.txt")):
        for entry in re.split(r"(?m)^## ", path.read_text(encoding="utf-8"))[1:]:
            slug, _, details = entry.partition("\n")
            if slug in extensions or slug not in catalogue or catalogue[slug][0] != path.stem[3:]:
                raise ValueError(f"Unexpected article {slug!r} in {path.name}")
            blocks = article_blocks(details)
            links = {key for _, key in LINK.findall(details)}
            if (
                sum(block.startswith("### ") for block in blocks) < 2
                or not links
                or slug in links
                or links - targets.keys()
            ):
                raise ValueError(f"Invalid article extension for {slug!r}")
            extensions[slug] = blocks
    if not extensions:
        raise ValueError(f"No article extensions in {data}")
    return extensions


def extend_articles(apps, schema_editor, *, data=DATA):
    initial = import_module(".0015_basic_computer_science", __package__)
    expansion = import_module(".0016_expand_basic_computer_science", __package__)
    practice = import_module(".0017_complete_basic_computer_science_collection", __package__)
    areas = [
        area
        for directory in (initial.DATA, expansion.DATA, practice.DATA)
        for area in read_subject_areas(directory)
    ]
    keys = expansion.earlier_articles(areas)
    catalogue = {slug: identity for identity, slug in keys.items()}
    database = schema_editor.connection.alias
    pages = apps.get_model("knowledge", "Page").objects.using(database)
    visible = Q(published=True) & (Q(author__isnull=True) | Q(published_revision__status="approved"))
    public_pages = pages.filter(visible)
    targets, _ = initial.advanced_paths(public_pages)
    targets.update(dict.fromkeys(catalogue, (None, "en")))
    basic_pages = public_pages.filter(
        knowledge_topic__group__forum__slug=initial.FORUM_SLUG, article_language="en",
    )
    for group, number, slug in basic_pages.values_list(
        "knowledge_topic__group__slug", "knowledge_topic__number", "slug",
    ):
        if key := keys.get((group, number)):
            targets[key] = (slug, "en")

    extensions = read_extensions(data, catalogue, targets)
    editions = basic_pages.filter(
        author_id__isnull=True, published_revision_id__isnull=True,
        knowledge_topic__number__in=[catalogue[slug][1] for slug in extensions],
    ).select_related("knowledge_topic__group")
    now = timezone.now()
    for page in editions.iterator(chunk_size=100):
        topic = page.knowledge_topic
        key = keys.get((topic.group.slug, topic.number))
        if key not in extensions:
            continue
        supplement = render_article(Article(key, page.title, page.summary, extensions[key], ()), targets)
        if supplement in page.content_html:
            continue
        basic_pages.filter(
            pk=page.pk, content_html=page.content_html,
            author_id__isnull=True, published_revision_id__isnull=True,
        ).update(content_html=f"{page.content_html}\n{supplement}", updated_at=now)


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0018_format_basic_computer_science_previews")]
    operations = [migrations.RunPython(extend_articles, migrations.RunPython.noop)]
