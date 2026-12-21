import re
from collections import defaultdict
from xml.etree import ElementTree

from django.test import TestCase, override_settings
from django.urls import reverse

from .content import article_document
from .models import KnowledgeForum, Page


FORUM = "basic-computer-science"
ARTICLE_COUNT = 2000
SUBJECT_COUNT = 75
LINK = re.compile(r'<a href="(/pages/[^\"]+/)" hreflang="(en|de)">')


@override_settings(SITE_URL="")
class BasicComputerScienceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.forum = KnowledgeForum.objects.get(slug=FORUM)
        cls.articles = list(Page.objects.indexable().filter(
            knowledge_topic__group__forum=cls.forum,
        ).select_related("knowledge_topic"))

    def test_collection_is_linked_from_the_knowledge_hub_and_search(self):
        directory_path = self.forum.get_absolute_url()
        hub = self.client.get(reverse("knowledge"))
        html = hub.content.decode()
        self.assertLess(html.index('id="knowledge-search"'), html.index(directory_path))
        directory = self.client.get(directory_path, {"lang": "de"})
        self.assertEqual(directory.context["content_language"], "en")
        self.assertContains(directory, reverse("knowledge_forum", args=["advanced-computer-science"]))
        discussion = self.client.get(self.forum.discussion_category.get_absolute_url())
        self.assertContains(discussion, directory_path)
        search = self.client.get(reverse("knowledge"), {"q": "Fenwick Trees"})
        self.assertContains(search, reverse("page_detail", args=[f"{FORUM}-fenwick-trees"]))
        new_search = self.client.get(reverse("knowledge"), {"q": "Zero-Based Indexing", "lang": "de"})
        self.assertEqual(new_search.context["knowledge_pages"][0].slug, f"{FORUM}-zero-based-indexing")

    def test_subject_directory_and_article_breadcrumbs(self):
        directory_path = self.forum.get_absolute_url()
        directory = self.client.get(directory_path)
        self.assertEqual(len(directory.context["subject_links"]), SUBJECT_COUNT)
        self.assertNotContains(directory, 'class="knowledge-topic"')
        subject = "reading-and-running-code"
        subject_path = reverse("knowledge_subject", args=[FORUM, subject])
        self.assertContains(directory, f'id="{subject}"><a href="{subject_path}"')
        first = directory.context["subject_links"][0]
        self.assertEqual(first["path"], subject_path)
        section = self.client.get(subject_path)
        self.assertContains(section, 'class="knowledge-topic"', count=30)
        self.assertContains(section, f'rel="canonical" href="http://testserver{subject_path}"')
        self.assertContains(section, f'href="{directory_path}"')
        path = reverse("page_detail", args=[f"{FORUM}-annotated-worked-program"])
        self.assertContains(section, path)
        article = self.client.get(path)
        self.assertContains(article, f'href="{subject_path}"')
        self.assertContains(article, "<pre><code>")
        self.assertContains(article, "<code>2,7</code>")
        self.assertEqual(self.client.get(reverse("knowledge_subject", args=[FORUM, "missing"])).status_code, 404)

    def test_all_articles_are_indexable(self):
        self.assertEqual(len(self.articles), ARTICLE_COUNT)
        self.assertEqual(
            {article.knowledge_topic.number for article in self.articles}, set(range(1, ARTICLE_COUNT + 1))
        )
        self.assertTrue(all(article.article_language == "en" for article in self.articles))
        urls = {f"http://testserver{article.get_absolute_url()}" for article in self.articles}
        self.assertEqual(len(urls), ARTICLE_COUNT)
        for sitemap_name in ("sitemap", "page_sitemap"):
            xml = ElementTree.fromstring(self.client.get(reverse(sitemap_name)).content)
            locations = {node.text for node in xml.findall(".//{*}loc")}
            self.assertEqual(urls - locations, set(), sitemap_name)
            if sitemap_name == "sitemap":
                subject_paths = {f"http://testserver{group.url_for('en')}" for group in self.forum.groups.all()}
                self.assertEqual(subject_paths - locations, set())
        path = reverse("page_detail", args=[f"{FORUM}-conjugate-gradient"])
        article = self.client.get(path)
        self.assertContains(article, f'rel="canonical" href="http://testserver{path}"')
        self.assertContains(article, 'class="knowledge-prose" lang="en"')
        self.assertContains(article, "katex.min.js")
        self.assertContains(article, 'id="article-sources-title"')
        self.assertNotContains(article, "noindex")

    def test_expanded_article_retains_its_canonical_url_and_sources(self):
        slug = f"{FORUM}-tracing-program-state"
        path = reverse("page_detail", args=[slug])
        article = Page.objects.get(slug=slug)
        document = article_document(article.content_html)
        prose = re.sub(r"<[^>]+>", " ", document["html"])
        self.assertGreaterEqual(len(prose.split()), 250)
        response = self.client.get(path)
        self.assertContains(response, f'rel="canonical" href="http://testserver{path}"')
        self.assertContains(response, "Keep names and objects in separate columns")
        self.assertContains(response, "Trace backward from a failed expectation")
        self.assertContains(response, 'id="article-sources-title"')
        self.assertNotContains(response, "noindex")

    def test_expanded_python_example_preserves_its_blank_line(self):
        path = reverse("page_detail", args=[f"{FORUM}-syntax-and-runtime-failures"])
        response = self.client.get(path)
        self.assertContains(response, "<pre><code>def minutes_per_record")
        self.assertContains(response, "\n\nassert minutes_per_record(15, 3)")
        self.assertNotContains(response, chr(96) * 3)

    def test_every_article_has_sections_sources_and_at_least_two_valid_links(self):
        public_paths = {
            reverse("page_detail", args=[slug]): language
            for slug, language in Page.objects.indexable().values_list("slug", "article_language")
        }
        for article in self.articles:
            with self.subTest(slug=article.slug):
                document = article_document(article.content_html)
                self.assertNotRegex(article.summary, r"\\[\[(]")
                self.assertNotRegex(article.knowledge_topic.subjects, r"\\[\[(]")
                self.assertGreaterEqual(len(document["headings"]), 2)
                self.assertTrue(document["references"])
                links = set(LINK.findall(document["html"]))
                self.assertGreaterEqual(len(links), 2)
                for path, language in links:
                    self.assertNotEqual(path, article.get_absolute_url())
                    self.assertEqual(public_paths.get(path), language)

    def test_both_advanced_editions_link_to_the_same_basic_concepts(self):
        editions = defaultdict(dict)
        basic_paths = {article.get_absolute_url() for article in self.articles}
        pages = Page.objects.indexable().filter(
            knowledge_topic__group__forum__slug="advanced-computer-science",
        ).select_related("knowledge_topic")
        for page in pages:
            document = article_document(page.content_html)
            links = {path for path, language in LINK.findall(document["html"]) if language == "en" and path in basic_paths}
            self.assertGreaterEqual(len(links), 2, page.slug)
            editions[page.knowledge_topic.number][page.article_language] = links
        self.assertEqual(editions.keys(), set(range(1, 101)))
        for variants in editions.values():
            self.assertEqual(variants["en"], variants["de"])
