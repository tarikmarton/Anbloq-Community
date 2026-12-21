"""Locale integration, catalog integrity, and bidirectional rendering."""
import gettext
import re
from collections import Counter

from django.conf import settings
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import translation

from knowledge.wikipedia import SUPPORTED_LANGUAGES, _article_sections


NEW_LANGUAGES = ("es", "fr", "pt", "ru", "ar", "hi")
PLACEHOLDER = re.compile(r"%\([^)]+\)[#0\- +]*\d*(?:\.\d+)?[a-zA-Z]|%%")


class TranslationCatalogTests(SimpleTestCase):
    def test_all_catalogs_are_complete_and_preserve_format_parameters(self):
        reference = None
        for language in NEW_LANGUAGES:
            with self.subTest(language=language):
                path = settings.BASE_DIR / "locale" / language / "LC_MESSAGES" / "django.mo"
                with path.open("rb") as handle:
                    catalog = gettext.GNUTranslations(handle)
                sources = {key[0] if isinstance(key, tuple) else key for key in catalog._catalog} - {""}
                self.assertGreater(len(sources), 1700)
                if reference is None:
                    reference = sources
                self.assertEqual(sources, reference)
                for key, value in catalog._catalog.items():
                    if not key:
                        continue
                    source = key[0] if isinstance(key, tuple) else key
                    self.assertTrue(value.strip(), (language, source))
                    self.assertEqual(
                        Counter(PLACEHOLDER.findall(source)),
                        Counter(PLACEHOLDER.findall(value)),
                        (language, source),
                    )
                    self.assertNotRegex(value, r"__P\d+__|__UNKNOWN__|\bAB\d{4}")
                for source in ("Settings", "Log in", "Politics", "New blog", "Knowledge search"):
                    self.assertNotEqual(catalog.gettext(source), source)

    def test_russian_plural_agreement_includes_teens_and_compound_numbers(self):
        with translation.override("ru"):
            for number, noun in ((1, "ответ"), (2, "ответа"), (5, "ответов"), (11, "ответов"), (21, "ответ"), (22, "ответа"), (25, "ответов")):
                with self.subTest(number=number):
                    text = translation.ngettext("%(counter)s reply", "%(counter)s replies", number) % {"counter": number}
                    self.assertEqual(text, f"{number} {noun}")

    def test_arabic_plural_counts_render_without_losing_the_number(self):
        with translation.override("ar"):
            for number in (0, 1, 2, 3, 11, 100, 102):
                text = translation.ngettext("%(counter)s reply", "%(counter)s replies", number) % {"counter": number}
                self.assertIn(str(number), text)
                self.assertNotIn("reply", text)

    def test_arabic_email_is_right_to_left(self):
        with translation.override("ar"):
            content = render_to_string("accounts/email/base.html")
        self.assertIn('lang="ar" dir="rtl"', content)

    def test_wikipedia_allowlist_and_introduction_match_interface_languages(self):
        self.assertEqual(SUPPORTED_LANGUAGES, {code for code, _ in settings.LANGUAGES})
        for language in NEW_LANGUAGES:
            with self.subTest(language=language):
                sections = _article_sections("A preserved introduction.", [], language)
                self.assertTrue(sections[0]["heading"])
                self.assertEqual(sections[0]["body"], "A preserved introduction.")
        self.assertNotIn("evil.example", SUPPORTED_LANGUAGES)


class LanguageIntegrationTests(TestCase):
    def test_each_new_language_renders_its_navigation_direction_and_metadata(self):
        for language in NEW_LANGUAGES:
            with self.subTest(language=language), translation.override(language):
                response = self.client.get(reverse("home"), {"lang": language})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Language"], language)
                direction = "rtl" if language == "ar" else "ltr"
                self.assertContains(response, f'<html lang="{language}" dir="{direction}">')
                self.assertContains(response, translation.gettext("New blog"))
                self.assertContains(response, f'hreflang="{language}"')
                for code, _name in settings.LANGUAGES:
                    self.assertContains(response, f'<option value="{code}" lang="{code}"')

    def test_changing_language_removes_the_old_explicit_query_language(self):
        response = self.client.get(reverse("search"), {"lang": "ar", "q": "archive", "page": "2"})
        next_url = response.context["language_switch_next"]
        self.assertEqual(next_url, reverse("search") + "?q=archive&page=2")
        result = self.client.post(reverse("set_language"), {"language": "fr", "next": next_url}, follow=True)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, "fr")
        self.assertEqual(result["Content-Language"], "fr")
        self.assertContains(result, 'lang="fr" dir="ltr"')

    def test_browser_language_regions_resolve_to_supported_locales(self):
        for preference, language in (("es-MX", "es"), ("pt-BR", "pt"), ("ar-EG", "ar"), ("hi-IN", "hi")):
            with self.subTest(preference=preference):
                response = self.client.get(reverse("home"), HTTP_ACCEPT_LANGUAGE=preference)
                self.assertEqual(response["Content-Language"], language)

    def test_knowledge_uses_every_new_language_without_an_english_fallback(self):
        for language in NEW_LANGUAGES:
            with self.subTest(language=language):
                response = self.client.get(reverse("knowledge"), {"lang": language})
                self.assertEqual(response.context["knowledge_language"], language)
                self.assertContains(response, f'data-language="{language}"')
                supported = response.context["knowledge_languages"].split(",")
                self.assertEqual(set(supported), SUPPORTED_LANGUAGES)

    def test_legal_pages_are_translated_and_keep_their_links_and_anchors(self):
        for language in NEW_LANGUAGES:
            with self.subTest(language=language):
                terms = self.client.get(reverse("terms"), {"lang": language}, follow=True)
                privacy = self.client.get(reverse("legal"), {"lang": language})
                self.assertEqual(terms.status_code, 200)
                self.assertEqual(privacy.status_code, 200)
                self.assertContains(terms, 'id="withdrawal"')
                self.assertContains(terms, f'href="{reverse("imprint")}"')
                self.assertNotContains(terms, "Reading, posting, commenting, and the archive are free.")
                self.assertNotContains(privacy, "The controller for data processing on Anbloq is the provider")

    def test_arabic_manifest_and_offline_page_declare_direction(self):
        manifest = self.client.get(reverse("webmanifest"), {"lang": "ar"})
        self.assertEqual(manifest.json()["lang"], "ar")
        self.assertEqual(manifest.json()["dir"], "rtl")
        offline = self.client.get(reverse("offline"), {"lang": "ar"})
        self.assertContains(offline, 'lang="ar" dir="rtl"')
