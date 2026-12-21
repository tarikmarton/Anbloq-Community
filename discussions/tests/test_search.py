from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from ..models import Category, Comment, Post, Tag
from ..models.taxonomy import ADULT_FORUM_SLUG
from ..search import PostFilters, parse_query, search_posts


def blog_titles(response):
    return [post.title for post in response.context["posts"]]


class SearchQueryParsingTests(TestCase):
    def test_operators_are_read_and_common_words_are_ignored(self):
        parsed = parse_query(
            '"eu ai act" the -crypto #Election @alice in:politics type:analyse year:2026 is:locked'
        )

        self.assertEqual([term.label for term in parsed.terms], ["“eu ai act”"])
        self.assertEqual([term.label for term in parsed.excluded], ["crypto"])
        self.assertEqual(parsed.tags, ["Election"])
        self.assertEqual(parsed.authors, ["alice"])
        self.assertEqual(parsed.forums, ["politics"])
        self.assertEqual(parsed.types, [Post.PostType.ANALYSIS])
        self.assertEqual(str(parsed.after), "2026-01-01")
        self.assertEqual(str(parsed.before), "2027-01-01")
        self.assertEqual(parsed.flags, {"locked"})
        self.assertEqual(parsed.ignored, ["the"])

    def test_unknown_filters_are_reported_instead_of_silently_matching(self):
        parsed = parse_query("type:nonsense after:yesterday")

        self.assertEqual(parsed.unknown, ["type:nonsense", "after:yesterday"])
        self.assertFalse(parsed.terms)

    def test_war_is_a_search_word_not_a_german_stopword(self):
        parsed = parse_query("the war in Ukraine")

        self.assertEqual([term.label for term in parsed.terms], ["war", "Ukraine"])


class SearchRelevanceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.author = User.objects.create_user(username="archivist", password="test-pass-123")
        self.politics = Category.objects.get(slug="politics")
        self.eu_forum = Category.objects.get(slug="europe--eu")
        self.gaming = Category.objects.get(slug="gaming")

    def post(self, title, content, category=None, **extra):
        category = category or self.politics
        return Post.objects.create(
            title=title, content=content, author=self.author, category=category, **extra
        )

    def search(self, query, **params):
        return self.client.get(reverse("search"), {"q": query, "tab": "blogs", **params})

    def test_words_match_whole_words_and_word_starts_only(self):
        self.post("Warning signs in parliament", "A warning about procedure.")
        self.post("The war in Ukraine enters its fifth year", "Front lines and diplomacy.")
        self.post("Neutral countries", "Switzerland stays neutral.")

        self.assertEqual(blog_titles(self.search("war")), ["The war in Ukraine enters its fifth year"])
        self.assertEqual(blog_titles(self.search("eu")), [])

    def test_every_word_must_match(self):
        self.post("EU budget talks", "Member states argue about the budget.")
        self.post("EU crypto rules", "The EU agrees on crypto asset rules.")

        self.assertEqual(blog_titles(self.search("eu crypto")), ["EU crypto rules"])

    def test_synonyms_across_languages(self):
        self.post("Who decides the next election?", "Turnout and polling in the European Union.")

        self.assertEqual(
            blog_titles(self.search("EU Wahl")), ["Who decides the next election?"]
        )

    def test_title_match_ranks_above_text_match(self):
        self.post(
            "Weekly politics notes",
            "Long notes. " * 40 + "One line mentions Minecraft servers.",
            category=self.gaming,
        )
        self.post("Minecraft server preservation", "Old worlds and backups.", category=self.gaming)

        titles = blog_titles(self.search("minecraft"))

        self.assertEqual(titles[0], "Minecraft server preservation")

    def test_excluded_words_and_structured_filters(self):
        tagged = self.post("EU election coverage", "Polls across the union.", category=self.eu_forum)
        tagged.tags.add(Tag.objects.create(name="Election"))
        self.post("EU election and crypto", "Crypto money in campaigns.")
        self.post("Gaming election", "A fictional election in a strategy game.", category=self.gaming)

        self.assertEqual(blog_titles(self.search("election -crypto in:politics")), ["EU election coverage"])
        self.assertEqual(blog_titles(self.search("#Election")), ["EU election coverage"])
        self.assertEqual(
            set(blog_titles(self.search("@archivist election"))),
            {"EU election coverage", "EU election and crypto", "Gaming election"},
        )

    def test_far_weaker_matches_are_hidden_but_can_be_shown(self):
        self.post("Cybersecurity basics", "Cybersecurity " * 10)
        self.post(
            "Unrelated weekly notes",
            "Lots of unrelated words. " * 80 + "cybersecurity",
        )

        hidden = search_posts(parse_query("cybersecurity"), PostFilters(), include_nsfw=False)
        shown = search_posts(
            parse_query("cybersecurity"), PostFilters(), include_nsfw=False, show_all=True
        )

        self.assertEqual(hidden.count, 1)
        self.assertEqual(hidden.hidden, 1)
        self.assertEqual(shown.count, 2)

    def test_deleted_and_nsfw_blogs_stay_out_for_readers_without_nsfw(self):
        adult = Category.objects.get(slug=ADULT_FORUM_SLUG)
        self.post("Festival harm reduction", "Safer use advice.", category=adult, is_nsfw=True)
        self.post("Festival harm reduction removed", "Gone.", deleted=True)

        self.assertEqual(blog_titles(self.search("festival")), [])

    def test_results_explain_why_they_matched_and_escape_markup(self):
        self.post("<script>alert(1)</script> Minecraft", "Minecraft history.", category=self.gaming)

        response = self.search("minecraft")

        self.assertContains(response, "Relevance 100 %")
        self.assertContains(response, "title: minecraft")
        self.assertContains(response, "&lt;script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")

    def test_comments_tab_links_to_the_comment(self):
        post = self.post("Archive policy", "How long should threads stay?")
        comment = Comment.objects.create(
            post=post, author=self.author, content="Preservation matters more than tidiness."
        )

        response = self.client.get(reverse("search"), {"q": "preservation", "tab": "comments"})

        self.assertContains(response, f"#comment-{comment.pk}")
        self.assertEqual(response.context["counts"]["comments"], 1)

    def test_misspelled_word_is_corrected_when_nothing_matches(self):
        self.post("Minecraft server history", "Old worlds.", category=self.gaming)

        response = self.client.get(reverse("search"), {"q": "minecarft"})

        self.assertEqual(response.context["corrected_from"], "minecarft")
        self.assertEqual(blog_titles(response), ["Minecraft server history"])

        exact = self.client.get(reverse("search"), {"q": "minecarft", "exact": "1"})
        self.assertEqual(exact.context["counts"]["all"], 0)

    def test_exact_username_is_a_direct_hit(self):
        response = self.client.get(reverse("search"), {"q": "archivist"})

        self.assertEqual(response.context["direct_hits"][0][0], "person")
        self.assertContains(response, "exact username")


class SearchNavigationTests(TestCase):
    def test_search_has_its_own_header_tab(self):
        response = self.client.get(reverse("search"))

        self.assertContains(response, "Search syntax")
        self.assertContains(
            response,
            f'<a href="{reverse("search")}" aria-current="page">',
        )
        self.assertContains(response, '<meta name="robots" content="noindex, follow">')
