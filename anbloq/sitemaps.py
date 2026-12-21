from discussions.sitemaps import (
    BlogSitemap,
    CategorySitemap,
    StaticSitemap,
    TagSitemap,
)
from knowledge.sitemaps import KnowledgeForumSitemap, PageSitemap

SITEMAPS = {
    "static": StaticSitemap,
    "blogs": BlogSitemap,
    "forums": CategorySitemap,
    "tags": TagSitemap,
    "pages": PageSitemap,
    "knowledge_forums": KnowledgeForumSitemap,
}
