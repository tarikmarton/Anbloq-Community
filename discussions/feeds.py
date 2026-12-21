"""RSS 2.0 and Atom feeds for the newest public blogs.

Feeds only contain blogs that anyone may read: no deleted blogs, no traces,
nothing marked NSFW, and nothing from the +18 forum.
"""

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.syndication.views import Feed
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.feedgenerator import Atom1Feed
from django.utils.html import strip_tags
from django.utils.text import Truncator
from django.utils.translation import gettext as _

from .models import Category, Post, Tag
from .models.taxonomy import ADULT_FORUM_SLUG

FEED_ITEM_LIMIT = 30


def _absolute(path):
    # Without SITE_URL the syndication framework prefixes the requesting host.
    return f"{settings.SITE_URL}{path}" if settings.SITE_URL else path


def public_blogs():
    return (
        Post.objects.filter(deleted=False, is_nsfw=False)
        .exclude(post_type=Post.PostType.TRACE)
        .exclude(Q(category__slug=ADULT_FORUM_SLUG) | Q(category__parent__slug=ADULT_FORUM_SLUG))
        .select_related("author", "category")
        .prefetch_related("tags")
        .order_by("-created_at", "-pk")
    )


class LatestBlogsFeed(Feed):
    url_name = "feed_latest"
    url_suffix = ""

    def url_args(self, obj):
        return []

    def feed_url(self, obj=None):
        return _absolute(reverse(self.url_name + self.url_suffix, args=self.url_args(obj)))

    def title(self, obj=None):
        return _("Anbloq: newest blogs")

    def description(self, obj=None):
        return _("The newest public blogs on Anbloq.")

    def link(self, obj=None):
        return _absolute(reverse("home"))

    def items(self, obj=None):
        return public_blogs()[:FEED_ITEM_LIMIT]

    def item_title(self, item):
        return item.title

    def item_description(self, item):
        return Truncator(strip_tags(item.content)).words(80)

    def item_link(self, item):
        return _absolute(item.get_absolute_url())

    def item_guid(self, item):
        return self.item_link(item)

    def item_pubdate(self, item):
        return item.created_at

    def item_updateddate(self, item):
        return item.updated_at

    def item_author_name(self, item):
        return item.author.username

    def item_author_link(self, item):
        return _absolute(reverse("profile", args=[item.author.username]))

    def item_categories(self, item):
        return [item.category.localized_name, *(tag.name for tag in item.tags.all())]


class ForumFeed(LatestBlogsFeed):
    def get_object(self, request, slug):
        category = get_object_or_404(Category, slug=slug)
        if category.is_adult:
            raise Http404
        return category

    def title(self, obj):
        return _("Anbloq: %(forum)s") % {"forum": obj.localized_name}

    def description(self, obj):
        return _("The newest public blogs in %(forum)s on Anbloq.") % {"forum": obj.localized_name}

    def link(self, obj):
        return _absolute(obj.get_absolute_url())

    url_name = "feed_forum"

    def url_args(self, obj):
        return [obj.slug]

    def items(self, obj):
        return public_blogs().filter(
            Q(category=obj) | Q(subcategory=obj) | Q(category__parent=obj)
        )[:FEED_ITEM_LIMIT]


class TagFeed(LatestBlogsFeed):
    def get_object(self, request, slug):
        return get_object_or_404(Tag, slug=slug)

    def title(self, obj):
        return _("Anbloq: #%(tag)s") % {"tag": obj.name}

    def description(self, obj):
        return _("The newest public blogs tagged #%(tag)s on Anbloq.") % {"tag": obj.name}

    def link(self, obj):
        return _absolute(obj.get_absolute_url())

    url_name = "feed_tag"

    def url_args(self, obj):
        return [obj.slug]

    def items(self, obj):
        return public_blogs().filter(tags=obj)[:FEED_ITEM_LIMIT]


class MemberFeed(LatestBlogsFeed):
    def get_object(self, request, username):
        return get_object_or_404(User, username=username, is_active=True)

    def title(self, obj):
        return _("Anbloq: blogs by @%(username)s") % {"username": obj.username}

    def description(self, obj):
        return _("The newest public blogs by @%(username)s on Anbloq.") % {"username": obj.username}

    def link(self, obj):
        return _absolute(reverse("profile", args=[obj.username]))

    url_name = "feed_member"

    def url_args(self, obj):
        return [obj.username]

    def items(self, obj):
        return public_blogs().filter(author=obj)[:FEED_ITEM_LIMIT]


def atom(feed_class):
    """Atom variant of an RSS feed class."""
    return type(
        f"{feed_class.__name__}Atom",
        (feed_class,),
        {"feed_type": Atom1Feed, "subtitle": feed_class.description, "url_suffix": "_atom"},
    )
