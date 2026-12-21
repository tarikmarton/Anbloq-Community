from importlib import import_module
from pathlib import Path

from django.db import migrations

DATA = Path(__file__).parent / "data" / "basic_computer_science_long_2"


def extend_foundations(apps, schema_editor):
    extension = import_module(".0019_extend_basic_computer_science_articles", __package__)
    extension.extend_articles(apps, schema_editor, data=DATA)


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0019_extend_basic_computer_science_articles")]
    operations = [migrations.RunPython(extend_foundations, migrations.RunPython.noop)]
