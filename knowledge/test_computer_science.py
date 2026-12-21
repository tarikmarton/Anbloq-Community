import re
from collections import defaultdict
from xml.etree import ElementTree

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .content import article_document
from .models import KnowledgeForum, Page


@override_settings(SITE_URL="")
class AdvancedComputerScienceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.forum = KnowledgeForum.objects.get(slug="advanced-computer-science")
        cls.articles = list(Page.objects.indexable().filter(
            knowledge_topic__group__forum=cls.forum,
        ).select_related("knowledge_topic"))

    def test_forum_discovers_both_catalogues_and_the_discussion_category(self):
        english_url = self.forum.get_absolute_url()
        german_url = self.forum.url_for("de")
        hub = self.client.get(reverse("knowledge"))
        self.assertContains(hub, "Advanced Computer Science")
        html = hub.content.decode()
        self.assertLess(html.index('id="knowledge-search"'), html.index(english_url))
        self.assertNotIn(self.forum.discussion_category, hub.context["primary_categories"])

        for language, path in (("en", english_url), ("de", german_url)):
            with self.subTest(language=language):
                response = self.client.get(path, headers={"Accept-Language": "de"})
                self.assertContains(response, 'class="knowledge-group"', count=10)
                self.assertContains(response, 'class="knowledge-topic"', count=100)
                self.assertContains(response, self.forum.discussion_category.get_absolute_url())
                self.assertEqual(response.context["content_language"], language)
                topics = [topic for group in response.context["groups"] for topic in group.topics.all()]
                self.assertEqual([topic.number for topic in topics], list(range(1, 101)))
                self.assertEqual([topic.public_article.article_language for topic in topics], [language] * 100)

        german_search = self.client.get(reverse("knowledge"), {"q": "Computeralgebra", "lang": "de"})
        self.assertContains(german_search, reverse("page_detail", args=["advanced-computer-science-computer-algebra-de"]))

    @override_settings(ANBLOQ_REQUIRE_EMAIL_VERIFICATION=False)
    def test_discussion_link_and_composer(self):
        category = self.client.get(self.forum.discussion_category.get_absolute_url())
        self.assertContains(category, self.forum.get_absolute_url())
        self.client.force_login(User.objects.create_user(username="computer-science-reader"))
        response = self.client.get(reverse("create_post"), {"forum": self.forum.slug})
        self.assertEqual(response.context["form"]["category"].value(), self.forum.discussion_category_id)

    def test_article_pairs_are_indexable_with_reciprocal_language_metadata(self):
        editions_by_topic = defaultdict(dict)
        for article in self.articles:
            editions_by_topic[article.knowledge_topic.number][article.article_language] = article.get_absolute_url()
        self.assertEqual(editions_by_topic.keys(), set(range(1, 101)))
        self.assertTrue(all(editions.keys() == {"en", "de"} for editions in editions_by_topic.values()))
        urls = {f"http://testserver{path}" for editions in editions_by_topic.values() for path in editions.values()}
        self.assertEqual(len(urls), 200)
        for sitemap_name in ("sitemap", "page_sitemap"):
            sitemap = ElementTree.fromstring(self.client.get(reverse(sitemap_name)).content)
            published_urls = {node.text for node in sitemap.findall(".//{*}loc")}
            self.assertEqual(urls - published_urls, set(), sitemap_name)
            if sitemap_name == "sitemap":
                for code in ("en", "de"):
                    self.assertIn(f"http://testserver{self.forum.url_for(code)}", published_urls)

        for number in (1, 12, 55, 100):
            editions = editions_by_topic[number]
            for language, path in editions.items():
                with self.subTest(path=path):
                    response = self.client.get(path)
                    self.assertContains(response, f'rel="canonical" href="http://testserver{path}"')
                    self.assertContains(response, f'class="knowledge-prose" lang="{language}"')
                    self.assertContains(response, f'"inLanguage": "{language}"')
                    self.assertContains(response, "katex.min.js")
                    self.assertContains(response, 'id="article-sources-title"')
                    self.assertNotContains(response, "noindex")
                    for code, alternate in {**editions, "x-default": editions["en"]}.items():
                        self.assertContains(response, f'hreflang="{code}" href="http://testserver{alternate}"')

        german_hott = self.client.get(editions_by_topic[12]["de"])
        self.assertContains(german_hott, 'href="/pages/advanced-mathematics-homotopietypentheorie/" hreflang="de"')

    def test_every_article_has_sections_formulas_sources_and_localized_links(self):
        languages_by_path = {
            reverse("page_detail", args=[slug]): language
            for slug, language in Page.objects.indexable().values_list("slug", "article_language")
        }
        for article in self.articles:
            with self.subTest(slug=article.slug):
                document = article_document(article.content_html)
                self.assertGreaterEqual(len(document["headings"]), 3)
                self.assertTrue(document["references"])
                self.assertIn(r"\[", document["text"])
                links = set(re.findall(r'<a href="(/pages/[^"]+/)" hreflang="(en|de)">', document["html"]))
                self.assertGreaterEqual(len(links), 2)
                for path, language in links:
                    self.assertNotEqual(path, article.get_absolute_url())
                    expected = "en" if path.startswith("/pages/basic-computer-science-") else article.article_language
                    self.assertEqual(language, expected)
                    self.assertEqual(languages_by_path.get(path), language)
