import json
import re

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from knowledge.models import Page

from ..models import Category, Post, Tag


class PublicSeoTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="archivist", password="test-pass-123")
        self.category = Category.objects.create(
            name="Politics",
            description="International political discussion.",
        )
        self.post = Post.objects.create(
            title="A durable thread about elections",
            content="This discussion should remain findable in the public archive.",
            author=self.user,
            category=self.category,
            post_type=Post.PostType.DISCUSSION,
        )
        self.tag = Tag.objects.create(name="Election")
        self.post.tags.add(self.tag)
        self.page = Page.objects.create(title="Sitemap topic", published=True)

    def test_robots_txt_points_google_at_the_public_sitemap(self):
        response = self.client.get(reverse("robots_txt"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/plain; charset=utf-8")
        self.assertContains(response, "Sitemap: http://testserver/sitemap.xml")
        self.assertContains(response, "Disallow: /admin/")
        self.assertContains(response, "Disallow: /posts/")
        self.assertContains(response, "Allow: /")

    def test_sitemap_includes_home_forums_blogs_and_pages(self):
        deleted = Post.objects.create(
            title="Removed thread",
            content="This should not be offered to crawlers.",
            author=self.user,
            category=self.category,
            deleted=True,
        )
        trace = Post.objects.create(
            title="A short trace",
            content="Traces are not durable blogs.",
            author=self.user,
            category=self.category,
            post_type=Post.PostType.TRACE,
        )

        second = Post.objects.create(
            title="A second election thread",
            content="Tags need more than one blog before crawlers see them.",
            author=self.user,
            category=self.category,
        )
        second.tags.add(self.tag)

        response = self.client.get(reverse("sitemap"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/xml")
        self.assertContains(response, "http://testserver/")
        self.assertNotContains(response, "http://testserver/archive/")
        self.assertNotContains(response, "http://testserver/search/")
        self.assertContains(response, "http://testserver/about/")
        self.assertNotContains(response, reverse("imprint"))
        self.assertContains(response, f"http://testserver{self.post.get_absolute_url()}")
        self.assertContains(response, f"http://testserver{self.category.get_absolute_url()}")
        self.assertContains(response, f"http://testserver{self.tag.get_absolute_url()}")
        self.assertContains(response, f"http://testserver{self.page.get_absolute_url()}")
        self.assertNotContains(response, deleted.get_absolute_url())
        self.assertNotContains(response, trace.get_absolute_url())

    def test_homepage_tells_google_what_the_site_is(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, '<link rel="canonical" href="http://testserver/">', html=False)
        self.assertContains(response, 'property="og:title" content="Anbloq"')
        self.assertContains(response, 'type="application/ld+json"')
        self.assertContains(response, '"@type": "WebSite"')
        self.assertContains(response, reverse("sitemap"))

    def test_blog_canonical_stays_on_the_blogs_url(self):
        response = self.client.get(f"/posts/{self.post.slug}/")
        canonical = f"http://testserver{self.post.get_absolute_url()}"

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'<link rel="canonical" href="{canonical}">', html=False)
        self.assertContains(response, '"@type": "DiscussionForumPosting"')
        self.assertContains(response, self.post.title)

    def test_page_sitemap_still_lists_published_knowledge_pages(self):
        response = self.client.get(reverse("page_sitemap"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.page.get_absolute_url())

    def json_ld_blocks(self, response):
        content = response.content.decode()
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', content, re.S)
        self.assertTrue(blocks, "page has no JSON-LD")
        return [json.loads(block) for block in blocks]

    def test_titles_and_share_tags_follow_each_page(self):
        response = self.client.get(reverse("login"))
        content = response.content.decode()

        self.assertNotIn("Â", content)
        self.assertIn("<title>Log in · Anbloq</title>", content)
        self.assertIn('property="og:title" content="Log in"', content)

        tag_response = self.client.get(self.tag.get_absolute_url())
        self.assertContains(tag_response, 'name="description" content="Blogs tagged #Election on Anbloq')
        self.assertContains(tag_response, 'property="og:description" content="Blogs tagged #Election on Anbloq')

    def test_paused_sales_are_not_listed(self):
        robots = self.client.get(reverse("robots_txt"))
        sitemap = self.client.get(reverse("sitemap"))
        premium = self.client.get(reverse("billing:premium"))

        self.assertNotContains(robots, "Allow: /billing/premium/")
        self.assertContains(robots, "Disallow: /billing/")
        self.assertContains(robots, "Disallow: /sources/*/edit/")
        self.assertNotContains(sitemap, reverse("billing:premium"))
        self.assertContains(sitemap, f"http://testserver{reverse('source_library')}")
        self.assertEqual(premium.status_code, 404)

    def test_structured_data_is_valid_json_with_breadcrumbs(self):
        post_graph = self.json_ld_blocks(self.client.get(self.post.get_absolute_url()))[0]["@graph"]
        posting = next(item for item in post_graph if item["@type"] == "DiscussionForumPosting")
        breadcrumb = next(item for item in post_graph if item["@type"] == "BreadcrumbList")

        self.assertEqual(posting["text"], self.post.content)
        self.assertEqual(posting["commentCount"], 0)
        self.assertEqual(breadcrumb["itemListElement"][1]["name"], self.category.localized_name)

        category_graph = self.json_ld_blocks(self.client.get(self.category.get_absolute_url()))[0]["@graph"]
        self.assertEqual(category_graph[0]["@type"], "CollectionPage")

        profile = self.json_ld_blocks(self.client.get(reverse("profile", args=[self.user.username])))[0]
        self.assertEqual(profile["@type"], "ProfilePage")
        self.assertEqual(profile["mainEntity"]["identifier"], self.user.username)

        home = self.json_ld_blocks(self.client.get(reverse("home")))[0]
        self.assertTrue(any("logo" in item for item in home["@graph"]))

    def test_utility_pages_ask_not_to_be_indexed(self):
        self.client.force_login(self.user)

        for url in (f"{reverse('knowledge_article')}?title=Archive", reverse("create_library_source"), reverse("source_library")):
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), '<meta name="robots" content="noindex, follow">', html=False)

        public_library = self.client.get(reverse("source_library"), {"scope": "public"})
        self.assertNotContains(public_library, 'name="robots"')

    def test_language_variants_have_hreflang_and_self_canonical(self):
        plain = self.client.get(reverse("about"))
        self.assertContains(plain, '<link rel="alternate" hreflang="de" href="http://testserver/about/?lang=de">', html=False)
        self.assertContains(plain, '<link rel="alternate" hreflang="en" href="http://testserver/about/?lang=en">', html=False)
        self.assertContains(plain, '<link rel="alternate" hreflang="x-default" href="http://testserver/about/">', html=False)

        german = self.client.get(reverse("about"), {"lang": "de"})
        self.assertContains(german, '<html lang="de" dir="ltr">', html=False)
        self.assertContains(german, '<link rel="canonical" href="http://testserver/about/?lang=de">', html=False)

        paged = self.client.get(reverse("home"), {"page": "2", "sort": "oldest", "lang": "de"})
        self.assertContains(paged, '<link rel="canonical" href="http://testserver/?page=2&amp;lang=de">', html=False)
        self.assertContains(paged, "og-default.png")

    @override_settings(SITE_URL="https://forum.example.org")
    def test_site_url_controls_canonical_sitemap_and_robots(self):
        home = self.client.get(reverse("home"))
        sitemap = self.client.get(reverse("sitemap"))
        robots = self.client.get(reverse("robots_txt"))

        self.assertContains(home, '<link rel="canonical" href="https://forum.example.org/">', html=False)
        self.assertContains(sitemap, f"https://forum.example.org{self.post.get_absolute_url()}")
        self.assertNotContains(sitemap, "http://testserver")
        self.assertContains(robots, "Sitemap: https://forum.example.org/sitemap.xml")
        feed = self.client.get(reverse("feed_latest"))
        self.assertContains(feed, f"https://forum.example.org{self.post.get_absolute_url()}")
        self.assertNotContains(feed, "http://testserver")

    @override_settings(
        SITE_URL="https://anbloq.example",
        CANONICAL_REDIRECT=True,
        ALLOWED_HOSTS=["testserver", "localhost", "anbloq.example"],
    )
    def test_other_hosts_redirect_to_site_url(self):
        response = self.client.get("/about/?ref=x")
        local = self.client.get("/about/", HTTP_HOST="localhost")

        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], "https://anbloq.example/about/?ref=x")
        self.assertEqual(local.status_code, 200)

    def test_empty_wikipedia_imports_and_thin_pages_stay_out_of_index(self):
        noindex = '<meta name="robots" content="noindex, follow">'
        copy = Page.objects.create(
            title="Imported topic",
            published=True,
            wikipedia_language="en",
            wikipedia_title="Imported topic",
        )
        lonely_tag = Tag.objects.create(name="Lonely")
        self.post.tags.add(lonely_tag)
        quiet_user = User.objects.create_user(username="quiet", password="test-pass-123")

        self.assertContains(self.client.get(copy.get_absolute_url()), noindex, html=False)
        self.assertNotContains(self.client.get(self.page.get_absolute_url()), noindex, html=False)
        self.assertNotContains(self.client.get(reverse("page_sitemap")), copy.get_absolute_url())
        self.assertContains(self.client.get(lonely_tag.get_absolute_url()), noindex, html=False)
        self.assertNotContains(self.client.get(reverse("sitemap")), lonely_tag.get_absolute_url())
        self.assertContains(self.client.get(reverse("profile", args=[quiet_user.username])), noindex, html=False)
        self.assertNotContains(self.client.get(reverse("profile", args=[self.user.username])), noindex, html=False)

    def test_blog_links_related_threads(self):
        related = Post.objects.create(
            title="An older election thread",
            content="Same forum, same tag.",
            author=self.user,
            category=self.category,
        )
        related.tags.add(self.tag)

        response = self.client.get(self.post.get_absolute_url())

        self.assertContains(response, "Related threads")
        self.assertContains(response, f'href="{related.get_absolute_url()}"')
