from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings


class DemoDataTests(TestCase):
    @override_settings(DEBUG=False)
    def test_seed_refuses_production(self):
        with self.assertRaisesMessage(CommandError, "local development"):
            call_command("seed_mvp", stdout=StringIO())
        self.assertFalse(User.objects.filter(username="anbloq_editor").exists())

    @override_settings(DEBUG=True)
    def test_demo_user_cannot_sign_in(self):
        call_command("seed_mvp", stdout=StringIO())
        self.assertFalse(User.objects.get(username="anbloq_editor").has_usable_password())
