from django.core.management.base import BaseCommand

from sources.importer import import_daily_sources, seed_default_import_rules


class Command(BaseCommand):
    help = "Import a daily batch of external source cards for Anbloq discussions."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=20,
            help="Maximum number of new source cards to create across all active rules.",
        )
        parser.add_argument(
            "--seed-rules-only",
            action="store_true",
            help="Create or update default automatic import rules without fetching sources.",
        )

    def handle(self, *args, **options):
        if options["seed_rules_only"]:
            created = seed_default_import_rules()
            self.stdout.write(
                self.style.SUCCESS(f"Default import rules ready. Created: {created}")
            )
            return

        totals = import_daily_sources(limit=options["limit"])
        self.stdout.write(
            self.style.SUCCESS(
                "Daily source import finished: "
                f"found={totals['found']}, created={totals['created']}, skipped={totals['skipped']}"
            )
        )
