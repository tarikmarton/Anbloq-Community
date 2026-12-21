import re
from html import escape
from importlib import import_module
from pathlib import Path

from django.db import migrations
from django.utils import timezone

from ._mathematics import CODE_BLOCK

DATA = Path(__file__).parent / "data" / "basic_computer_science_long_5"


def extend_analysis(apps, schema_editor):
    extension = import_module(".0019_extend_basic_computer_science_articles", __package__)
    extension.extend_articles(apps, schema_editor, data=DATA)


def restore_python_example(apps, schema_editor):
    extension = import_module(".0019_extend_basic_computer_science_articles", __package__)
    source = (extension.DATA / "01-reading-and-running-code.txt").read_text(encoding="utf-8")
    article = source.split("\n## syntax-and-runtime-failures\n", 1)[1].split("\n## ", 1)[0]
    code = CODE_BLOCK.search(article)
    if code is None:
        raise ValueError("Missing archived Python example")
    previous = "\n".join(f"<p>{escape(block)}</p>" for block in re.split(r"\n[ \t]*\n", code[0]))
    corrected = f"<pre><code>{escape(code[1])}</code></pre>"
    pages = apps.get_model("knowledge", "Page").objects.using(schema_editor.connection.alias).filter(
        slug="basic-computer-science-syntax-and-runtime-failures",
        author_id__isnull=True,
        published_revision_id__isnull=True,
    )
    for page in pages:
        if previous in page.content_html:
            pages.filter(pk=page.pk, content_html=page.content_html).update(
                content_html=page.content_html.replace(previous, corrected, 1), updated_at=timezone.now(),
            )


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0022_extend_basic_computer_science_systems")]
    operations = [
        migrations.RunPython(restore_python_example, migrations.RunPython.noop),
        migrations.RunPython(extend_analysis, migrations.RunPython.noop),
    ]
