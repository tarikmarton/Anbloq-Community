from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase

from ..models import Category, Comment, Post, Tag
from ..models.taxonomy import ADULT_FORUM_SLUG
from ..search import (
    PostFilters, parse_query, search_comments, search_forums, search_people,
    search_posts, search_tags, suggest_correction,
)


def blog_titles(results):
    posts = Post.objects.in_bulk(hit.pk for hit in results.hits)
    return [posts[hit.pk].title for hit in results.hits]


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

    def search(self, query):
        return search_posts(parse_query(query), PostFilters(), include_nsfw=False)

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

    def test_results_explain_title_matches(self):
        self.post("Minecraft timeline", "Minecraft history.", category=self.gaming)
        hit = self.search("minecraft").hits[0]
        self.assertEqual(hit.relevance, 100)
        self.assertIn("title: minecraft", hit.reasons)
        self.assertIn(("Minecraft", True), hit.title)

    def test_comment_matches(self):
        post = self.post("Archive policy", "How long should threads stay?")
        comment = Comment.objects.create(
            post=post, author=self.author, content="Preservation matters more than tidiness."
        )
        results = search_comments(parse_query("preservation"), PostFilters(), include_nsfw=False)
        self.assertEqual([hit.pk for hit in results.hits], [comment.pk])

    def test_misspelled_word_is_corrected_when_nothing_matches(self):
        self.post("Minecraft server history", "Old worlds.", category=self.gaming)
        parsed = parse_query("minecarft")
        results = search_posts(parsed, PostFilters(), include_nsfw=False)
        self.assertEqual(results.count, 0)
        self.assertEqual(suggest_correction(parsed, results.term_counts), "minecraft")

    def test_exact_username_is_a_direct_hit(self):
        people = search_people(parse_query("archivist"))
        self.assertEqual(people[0], self.author)
        self.assertIn("exact username", people[0].search_reasons)

    def test_hidden_categories_are_filtered_before_ranking(self):
        post = self.post("Filtered writing", "Hidden content", category=self.gaming)
        post.tags.add(Tag.objects.create(name="FilteredWriting"))
        Comment.objects.create(post=post, author=self.author, content="Filtered writing response")
        hidden = (self.gaming.slug,)
        filters = PostFilters(hidden_category_slugs=hidden)
        parsed = parse_query("Filtered writing")
        for lookup in (search_posts, search_comments):
            self.assertEqual(lookup(parsed, filters, include_nsfw=True, show_all=True).count, 0)
        for lookup, query in ((search_tags, "FilteredWriting"), (search_forums, "Gaming")):
            self.assertEqual(lookup(parse_query(query), include_nsfw=True, hidden_category_slugs=hidden), [])
