from importlib import import_module
from pathlib import Path

from django.db import migrations

DATA = Path(__file__).parent / "data" / "basic_computer_science_long_3"


def extend_programming(apps, schema_editor):
    extension = import_module(".0019_extend_basic_computer_science_articles", __package__)
    extension.extend_articles(apps, schema_editor, data=DATA)


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0020_extend_basic_computer_science_foundations")]
    operations = [migrations.RunPython(extend_programming, migrations.RunPython.noop)]
