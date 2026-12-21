from django.db.models import Count, Q
from django.urls import reverse

from anbloq.seo import SiteUrlSitemap

from .models import Category, Post, Tag
from .models.taxonomy import ADULT_FORUM_SLUG

# Tags with fewer public blogs are thin pages and stay out of search indexes.
MIN_TAG_BLOGS_FOR_INDEX = 2


class StaticSitemap(SiteUrlSitemap):
    def items(self):
        return (
            ("home", 1.0, "daily"),
            ("archive", 0.8, "daily"),
            ("archive_oldest", 0.5, "weekly"),
            ("archive_revived", 0.5, "weekly"),
            ("archive_controversial", 0.5, "weekly"),
            ("archive_ruins", 0.4, "weekly"),
            ("archive_on_this_day", 0.4, "weekly"),
            ("user_graveyard", 0.3, "weekly"),
            ("knowledge", 0.7, "weekly"),
            ("pages", 0.6, "weekly"),
            ("source_library", 0.5, "weekly"),
            ("about", 0.6, "monthly"),
            ("legal", 0.3, "yearly"),
            ("user_reviews:index", 0.4, "weekly"),
        )

    def location(self, item):
        return reverse(item[0])

    def priority(self, item):
        return item[1]

    def changefreq(self, item):
        return item[2]


class BlogSitemap(SiteUrlSitemap):
    changefreq = "weekly"
    priority = 0.8

    def items(self):
        return (
            Post.objects.filter(deleted=False, is_nsfw=False)
            .exclude(post_type=Post.PostType.TRACE)
            .order_by("-updated_at", "-pk")
        )

    def lastmod(self, post):
        return post.updated_at


class CategorySitemap(SiteUrlSitemap):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        return (
            Category.objects.filter(is_active=True)
            .exclude(slug=ADULT_FORUM_SLUG)
            .exclude(parent__slug=ADULT_FORUM_SLUG)
            .order_by("sort_order", "name", "pk")
        )


class TagSitemap(SiteUrlSitemap):
    changefreq = "weekly"
    priority = 0.5

    def items(self):
        public_blogs = Q(posts__deleted=False) & ~Q(posts__post_type=Post.PostType.TRACE)
        return (
            Tag.objects.annotate(public_blog_count=Count("posts", filter=public_blogs))
            .filter(public_blog_count__gte=MIN_TAG_BLOGS_FOR_INDEX)
            .order_by("name", "pk")
        )
