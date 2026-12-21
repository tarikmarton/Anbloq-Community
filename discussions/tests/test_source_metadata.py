from django.test import SimpleTestCase

from sources.metadata import source_platform_from_url


class SourcePlatformMetadataTests(SimpleTestCase):
    def test_known_archive_and_discussion_hosts_have_stable_labels(self):
        cases = {
            "https://news.ycombinator.com/item?id=1": "Hacker News",
            "https://stackoverflow.com/questions/1/example": "Stack Exchange",
            "https://en.wikipedia.org/wiki/Archive": "Wikipedia",
            "https://archive.org/details/example": "archive.org",
        }

        for source_url, expected_label in cases.items():
            with self.subTest(source_url=source_url):
                self.assertEqual(source_platform_from_url(source_url), expected_label)

    def test_unknown_host_uses_a_readable_fallback(self):
        self.assertEqual(
            source_platform_from_url("https://long-form.example/topic"), "Long Form"
        )
