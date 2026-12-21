import re
from xml.etree import ElementTree

from django.test import TestCase, override_settings
from django.urls import reverse

from .content import article_document
from .models import KnowledgeForum, Page

ARTICLE_LINK = re.compile(r'href="(/pages/[-a-z0-9]+/)"')
LOCALIZED_LINK = re.compile(r'href="(/pages/[-a-z0-9]+/)" hreflang="(en|de)"')


@override_settings(SITE_URL="")
class BasicMathematicsTests(TestCase):
    def test_catalogue_and_switching_between_forums(self):
        basic = KnowledgeForum.objects.get(slug="basic-mathematics")
        advanced = KnowledgeForum.objects.get(slug="advanced-mathematics")
        basic_url = basic.get_absolute_url()
        advanced_url = advanced.get_absolute_url()
        hub = self.client.get(reverse("knowledge"))
        self.assertContains(hub, f'href="{basic_url}"')
        self.assertContains(hub, f'href="{advanced_url}"')
        self.assertNotIn(basic.discussion_category, hub.context["primary_categories"])

        directory = self.client.get(basic_url)
        self.assertContains(directory, f'href="{basic_url}" aria-current="page"')
        self.assertContains(directory, f'href="{advanced_url}"')
        self.assertContains(directory, 'class="knowledge-topic"', count=500)
        self.assertContains(directory, 'class="knowledge-group"', count=21)
        self.assertContains(directory, basic.discussion_category.get_absolute_url())
        self.assertNotContains(directory, "Article planned")
        self.assertContains(self.client.get(advanced_url), f'href="{basic_url}"')

    def test_published_canonical_pages_are_searchable_and_in_the_sitemap(self):
        path = reverse("page_detail", args=["basic-mathematics-hensel-lemma"])
        article = self.client.get(path)
        self.assertContains(article, f'rel="canonical" href="http://testserver{path}"')
        self.assertContains(article, 'class="knowledge-prose" lang="en"')
        self.assertContains(article, 'href="/pages/basic-mathematics-unramified-extensions/" hreflang="en"')
        self.assertNotContains(article, "noindex")
        response = self.client.get(reverse("knowledge"), {"q": "Hensel", "lang": "de"})
        self.assertContains(response, path)

        sitemap = ElementTree.fromstring(self.client.get(reverse("sitemap")).content)
        urls = {node.text for node in sitemap.findall(".//{*}loc")}
        self.assertEqual(sum(url.startswith("http://testserver/pages/basic-mathematics-") for url in urls), 500)
        self.assertIn(f"http://testserver{path}", urls)

    def test_all_editorial_links_point_to_published_articles(self):
        articles = Page.objects.indexable().filter(
            knowledge_topic__group__forum__slug__in=["basic-mathematics", "advanced-mathematics"]
        ).select_related("knowledge_topic__group__forum")
        languages = {article.get_absolute_url(): article.article_language for article in articles}
        self.assertEqual(len(languages), 700)

        for article in articles:
            with self.subTest(article=article.slug):
                document = article_document(article.content_html)
                links = ARTICLE_LINK.findall(document["html"])
                if article.knowledge_topic.group.forum.slug == "basic-mathematics":
                    minimum = 1
                else:
                    minimum = 6 if article.knowledge_topic.number <= 10 else 3
                self.assertGreaterEqual(len(set(links)), minimum)
                self.assertTrue(set(links) <= languages.keys(), set(links) - languages.keys())
                self.assertNotIn(article.get_absolute_url(), links)
                self.assertIn(r"\[", document["html"])
                self.assertTrue(document["headings"])
                self.assertTrue(document["references"])
                if article.article_language == "de" and article.knowledge_topic.number > 10:
                    localized = dict(LOCALIZED_LINK.findall(document["html"]))
                    self.assertEqual(localized.keys(), set(links))
                    for link, language in localized.items():
                        self.assertEqual(language, languages[link])
                        self.assertEqual(language, "de" if link.startswith("/pages/advanced-mathematics-") else "en")

    def test_internal_article_urls_do_not_relax_external_link_sanitization(self):
        document = article_document(
            '<a href="/pages/example/" hreflang="en">Read</a> '
            '<a href="https://example.org">Source</a> '
            '<a href="//example.org/pages/example/">External</a> '
            '<a href="/pages/../account/">Outside</a> '
            '<a href="javascript:alert(1)" hreflang="!">Unsafe</a>'
        )
        self.assertIn('<a href="/pages/example/" hreflang="en">Read</a>', document["html"])
        self.assertIn('href="https://example.org" rel="nofollow ugc noopener noreferrer"', document["html"])
        self.assertNotIn('href="//', document["html"])
        self.assertNotIn('href="/pages/../', document["html"])
        self.assertNotIn("javascript:", document["html"])
        self.assertNotIn('hreflang="!"', document["html"])
