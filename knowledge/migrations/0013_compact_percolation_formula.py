from django.db import migrations
from django.db.models import Value
from django.db.models.functions import Replace
from django.utils import timezone

ORIGINAL_CONTEXT = r"selbstmeidende Pfade der Länge \(n\) aus."
EVENT_CONTEXT = ORIGINAL_CONTEXT + r" Sei \(E_n\) das Ereignis, dass mindestens einer davon offen ist."
ORIGINAL_EVENT = r"\Pr_p(0\text{ ist Startpunkt eines offenen selbstmeidenden Pfades der Länge }n)"
COMPACT_EVENT = r"\Pr_p(E_n)"


def compact_percolation_formula(apps, schema_editor):
    page = apps.get_model("knowledge", "Page")
    page.objects.using(schema_editor.connection.alias).filter(
        knowledge_topic__group__forum__slug="advanced-mathematics",
        knowledge_topic__group__slug="wahrscheinlichkeit-kombinatorik-und-moderne-diskrete-mathematik",
        knowledge_topic__number=95,
        article_language="de",
        published=True,
        author__isnull=True,
        published_revision__isnull=True,
        wikipedia_title="",
        content_html__contains=ORIGINAL_CONTEXT,
    ).filter(content_html__contains=ORIGINAL_EVENT).update(
        content_html=Replace(
            Replace("content_html", Value(ORIGINAL_CONTEXT), Value(EVENT_CONTEXT)),
            Value(ORIGINAL_EVENT),
            Value(COMPACT_EVENT),
        ),
        updated_at=timezone.now(),
    )


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0012_publish_german_mathematics")]
    operations = [migrations.RunPython(compact_percolation_formula, migrations.RunPython.noop)]
