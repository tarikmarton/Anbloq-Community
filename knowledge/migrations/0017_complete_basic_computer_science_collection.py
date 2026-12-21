from importlib import import_module
from pathlib import Path

from django.db import migrations

DATA = Path(__file__).parent / "data" / "basic_computer_science_practice"


def publish_articles(apps, schema_editor):
    expansion = import_module(".0016_expand_basic_computer_science", __package__)
    expansion.publish_expansion(apps, schema_editor, data=DATA, earlier=(expansion.DATA,))


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0016_expand_basic_computer_science")]
    operations = [
        # Keep published URLs available if the code is rolled back.
        migrations.RunPython(publish_articles, migrations.RunPython.noop),
    ]
