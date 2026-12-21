from anbloq.seo import SiteUrlSitemap

from .models import KnowledgeForum, Page


class PageSitemap(SiteUrlSitemap):
    changefreq = "monthly"
    priority = 0.7

    def items(self):
        return Page.objects.indexable().only("slug", "updated_at").order_by("pk")

    def lastmod(self, page):
        return page.updated_at


class KnowledgeForumSitemap(SiteUrlSitemap):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        paths = []
        for forum in KnowledgeForum.objects.prefetch_related("groups"):
            for language in forum.content_languages:
                paths.append(forum.url_for(language))
                if forum.has_subject_directory:
                    paths.extend(group.url_for(language) for group in forum.groups.all())
        return paths

    def location(self, path):
        return path
