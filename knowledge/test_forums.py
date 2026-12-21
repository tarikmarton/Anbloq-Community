from collections import defaultdict
from xml.etree import ElementTree

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from discussions.models import Category, Post
from sources.forms import ExternalThreadForm

from .models import KnowledgeForum, Page


@override_settings(SITE_URL="")
class KnowledgeForumTests(TestCase):
    def test_forum_is_discoverable_below_search_with_the_full_catalogue(self):
        forum = KnowledgeForum.objects.get(slug="advanced-mathematics")
        hub = self.client.get(reverse("knowledge"), {"lang": "de"})
        self.assertContains(hub, forum.get_absolute_url())
        html = hub.content.decode()
        self.assertLess(html.index('id="knowledge-search"'), html.index('id="knowledge-forums-title"'))
        self.assertNotIn(forum.discussion_category, hub.context["primary_categories"])

        directory = self.client.get(forum.get_absolute_url(), headers={"Accept-Language": "de"})
        self.assertContains(directory, 'class="knowledge-topic"', count=100)
        self.assertContains(directory, 'class="knowledge-group"', count=10)
        self.assertNotContains(directory, "Article planned")
        self.assertContains(directory, "Number Theory and the Langlands Program")
        self.assertContains(directory, "Algebraic Combinatorics")
        self.assertContains(directory, forum.discussion_category.get_absolute_url())
        german_url = forum.url_for("de")
        german_directory = self.client.get(german_url)
        self.assertContains(german_directory, "Zahlentheorie und Langlands-Programm")
        self.assertContains(german_directory, "Algebraische Kombinatorik")
        self.assertNotContains(german_directory, "Artikel geplant")
        self.assertContains(german_directory, "Regularitätsstrukturen")
        self.assertContains(german_directory, "Theorie rauer Pfade")
        for language, edition in (("en", directory), ("de", german_directory)):
            self.assertEqual(edition.context["content_language"], language)
            entries = [topic for group in edition.context["groups"] for topic in group.topics.all()]
            self.assertEqual([topic.public_article.article_language for topic in entries], [language] * 100)
            self.assertContains(edition, f'hreflang="en" href="http://testserver{forum.get_absolute_url()}"')
            self.assertContains(edition, f'hreflang="de" href="http://testserver{german_url}"')
        sitemap = self.client.get(reverse("sitemap"))
        self.assertContains(sitemap, forum.get_absolute_url())
        self.assertContains(sitemap, german_url)

    def test_all_article_pairs_have_distinct_canonical_urls_and_reciprocal_hreflang(self):
        pages = Page.objects.indexable().filter(
            knowledge_topic__group__forum__slug="advanced-mathematics",
        ).select_related("knowledge_topic")
        articles_by_number = defaultdict(dict)
        for page in pages:
            articles_by_number[page.knowledge_topic.number][page.article_language] = page.get_absolute_url()
        self.assertEqual(articles_by_number.keys(), set(range(1, 101)))
        self.assertTrue(all(editions.keys() == {"en", "de"} for editions in articles_by_number.values()))
        urls = {f"http://testserver{path}" for editions in articles_by_number.values() for path in editions.values()}
        self.assertEqual(len(urls), 200)
        for sitemap_name in ("sitemap", "page_sitemap"):
            sitemap = ElementTree.fromstring(self.client.get(reverse(sitemap_name)).content)
            self.assertTrue(urls <= {node.text for node in sitemap.findall(".//{*}loc")})

        for number in (*range(1, 12), 16, 90, 94, 95, 100):
            editions = articles_by_number[number]
            for language, path in editions.items():
                with self.subTest(path=path):
                    response = self.client.get(path)
                    self.assertContains(response, f'rel="canonical" href="http://testserver{path}"')
                    self.assertContains(response, f'class="knowledge-prose" lang="{language}"')
                    self.assertContains(response, f'"inLanguage": "{language}"')
                    for code, alternate in editions.items():
                        self.assertContains(response, f'hreflang="{code}" href="http://testserver{alternate}"')
                        self.assertContains(response, f'href="{alternate}" lang="{code}"')
                    self.assertContains(response, f'hreflang="x-default" href="http://testserver{editions["en"]}"')
                    self.assertContains(response, 'id="article-sources-title"')
                    self.assertContains(response, "katex.min.js")
                    self.assertNotContains(response, "noindex")
                    if number == 95 and language == "de":
                        self.assertContains(response, r"Sei \(E_n\) das Ereignis")
                        self.assertContains(response, r"\Pr_p(E_n)")

    def test_german_formalization_article_renders_code_and_is_searchable(self):
        path = reverse("page_detail", args=["advanced-mathematics-formalisierung-mathematischer-beweise"])
        response = self.client.get(path)
        self.assertContains(response, f'rel="canonical" href="http://testserver{path}"')
        self.assertContains(response, 'class="knowledge-prose" lang="de"')
        self.assertContains(response, '<pre><code>theorem swap_and')
        self.assertContains(response, 'id="source-2"')
        self.assertContains(response, 'href="/pages/advanced-mathematics-beweistheorie/" hreflang="de"')
        self.assertContains(response, 'href="/pages/basic-mathematics-group-isomorphism-theorems/" hreflang="en"')
        self.assertContains(self.client.get(reverse("knowledge"), {"q": "Formalisierung", "lang": "de"}), path)

    def test_unpublished_article_does_not_become_a_public_catalogue_link(self):
        article = Page.objects.get(
            article_language="en",
            knowledge_topic__number=1,
            knowledge_topic__group__forum__slug="advanced-mathematics",
        )
        article.published = False
        article.save(update_fields=["published"])
        directory = self.client.get(reverse("knowledge_forum", args=["advanced-mathematics"]))
        self.assertNotContains(directory, article.get_absolute_url())
        self.assertNotContains(self.client.get(reverse("page_sitemap")), article.get_absolute_url())
        self.assertEqual(self.client.get(article.get_absolute_url()).status_code, 404)

    def test_knowledge_search_finds_german_editorial_articles_and_links_to_wikipedia(self):
        response = self.client.get(reverse("knowledge"), {"q": "Frobenius Deformationsringe", "lang": "en"})
        self.assertContains(response, reverse("page_detail", args=["advanced-mathematics-galois-darstellungstheorie"]))
        self.assertContains(response, "https://en.wikipedia.org/wiki/Special:Search?")
        self.assertContains(response, 'data-detail-url="/knowledge/article/?lang=en"')
        self.assertContains(response, '<meta name="robots" content="noindex, follow">', html=False)

    def test_knowledge_search_picks_one_available_edition_per_matching_topic(self):
        paired_topics = set(Page.objects.public().filter(
            knowledge_topic__group__forum__slug="advanced-mathematics", knowledge_topic__number__lte=10,
        ).values_list("knowledge_topic_id", flat=True))
        for language in ("en", "de"):
            with self.subTest(language=language):
                response = self.client.get(reverse("knowledge"), {"q": "Langlands", "lang": language})
                matches = [
                    page for page in response.context["knowledge_pages"] if page.knowledge_topic_id
                ]
                self.assertEqual(len({page.knowledge_topic_id for page in matches}), len(matches))
                paired_matches = [page for page in matches if page.knowledge_topic_id in paired_topics]
                self.assertGreaterEqual(len(paired_matches), 3)
                self.assertTrue(all(page.article_language == language for page in paired_matches))

    def test_english_catalogue_falls_back_to_the_public_german_edition(self):
        topic_articles = Page.objects.filter(
            knowledge_topic__number=1,
            knowledge_topic__group__forum__slug="advanced-mathematics",
        )
        english = topic_articles.get(article_language="en")
        german = topic_articles.get(article_language="de")
        topic_articles.filter(pk=english.pk).update(published=False)
        directory = self.client.get(reverse("knowledge_forum", args=["advanced-mathematics"]))
        self.assertNotContains(directory, english.get_absolute_url())
        self.assertContains(directory, german.get_absolute_url())
        german_page = self.client.get(german.get_absolute_url())
        self.assertNotContains(german_page, english.get_absolute_url())

    @override_settings(ANBLOQ_REQUIRE_EMAIL_VERIFICATION=False)
    def test_discussion_composer_prefills_the_mathematics_forum(self):
        forum = KnowledgeForum.objects.get(slug="advanced-mathematics")
        category_page = self.client.get(forum.discussion_category.get_absolute_url())
        self.assertContains(category_page, forum.get_absolute_url())
        self.client.force_login(User.objects.create_user(username="math-reader"))
        response = self.client.get(reverse("create_post"), {"forum": forum.slug})
        self.assertEqual(response.context["form"]["category"].value(), forum.discussion_category_id)
        self.assertTrue(response.context["form"]["category"].is_hidden)
        self.assertNotContains(response, 'id="id_subcategory"')
        self.assertContains(response, forum.discussion_category.localized_name)


@override_settings(ANBLOQ_REQUIRE_EMAIL_VERIFICATION=False)
class DiscussionForumChoiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="forum-writer")
        self.client.force_login(self.user)
        self.knowledge = KnowledgeForum.objects.get(slug="advanced-mathematics").discussion_category
        self.section = Category.objects.create(name="Knowledge section", parent=self.knowledge)
        self.politics = Category.objects.get(slug="politics")
        self.url = reverse("create_post")
        self.data = {
            "title": "A discussion about the article",
            "content": "Which examples best illustrate the definitions in this article?",
            "category": self.knowledge.pk,
        }

    def test_normal_composers_only_offer_general_forums_and_sections(self):
        knowledge_ids = set(KnowledgeForum.objects.values_list("discussion_category_id", flat=True))
        for form in (self.client.get(self.url).context["form"], ExternalThreadForm()):
            choices = set(form.fields["category"].queryset.values_list("pk", flat=True))
            self.assertFalse(choices & knowledge_ids)
            self.assertIn(self.politics.pk, choices)
            self.assertIn(Category.objects.get(slug="18-plus").pk, choices)
            self.assertNotIn(self.section, form.fields["subcategory"].queryset)
        response = self.client.get(self.url, {"forum": self.politics.slug})
        self.assertEqual(response.context["form"]["category"].value(), self.politics.pk)
        self.assertFalse(response.context["form"]["category"].is_hidden)

    def test_normal_post_rejects_knowledge_ids(self):
        response = self.client.post(self.url, self.data)
        self.assertIn("category", response.context["form"].errors)
        response = self.client.post(self.url, {
            **self.data, "category": self.politics.pk, "subcategory": self.section.pk,
        })
        self.assertIn("subcategory", response.context["form"].errors)
        self.assertFalse(Post.objects.filter(author=self.user).exists())

    def test_knowledge_entry_is_specific_and_discussion_stays_editable(self):
        url = reverse("create_post", query={"forum": self.knowledge.slug})
        response = self.client.post(url, {**self.data, "category": self.politics.pk})
        self.assertIn("category", response.context["form"].errors)
        response = self.client.post(url, self.data)
        self.assertEqual(response.status_code, 302)
        post = Post.objects.get(author=self.user)
        self.assertEqual(post.category, self.knowledge)
        edit = reverse("edit_post", args=[post.slug])
        response = self.client.post(edit, {**self.data, "title": "Revised article discussion"})
        self.assertEqual(response.status_code, 302)
        post.refresh_from_db()
        self.assertEqual(post.category, self.knowledge)
        self.assertEqual(post.title, "Revised article discussion")
