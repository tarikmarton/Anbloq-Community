from django.contrib import admin

from .models import KnowledgeForum, KnowledgeGroup, KnowledgeTopic, Page, PageRevision


@admin.register(KnowledgeForum)
class KnowledgeForumAdmin(admin.ModelAdmin):
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)


@admin.register(KnowledgeGroup)
class KnowledgeGroupAdmin(admin.ModelAdmin):
    list_display = ("title", "forum", "position")
    list_filter = ("forum",)
    prepopulated_fields = {"slug": ("title",)}


@admin.register(KnowledgeTopic)
class KnowledgeTopicAdmin(admin.ModelAdmin):
    list_display = ("title", "group", "number")
    list_filter = ("group__forum", "group")
    search_fields = ("title", "title_de", "subjects", "subjects_de")


@admin.register(Page)
class PageAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "topic",
        "article_language",
        "wikipedia_language",
        "wikipedia_import_version",
        "published",
        "sort_order",
        "updated_at",
    )
    list_filter = ("published", "topic", "wikipedia_language")
    prepopulated_fields = {"slug": ("title",)}
    search_fields = ("title", "summary", "topic", "wikipedia_title")
    autocomplete_fields = ("knowledge_topic",)
    readonly_fields = ("image_width", "image_height")

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.revisions.exists():
            # Community submissions go through the same review queue, even in admin.
            return tuple(
                field.name for field in Page._meta.fields
                if field.name not in {"published", "knowledge_topic"}
            )
        return (
            *self.readonly_fields,
            "author",
            "content_html",
            "article_language",
            "published_revision",
        )


@admin.register(PageRevision)
class PageRevisionAdmin(admin.ModelAdmin):
    list_display = ("title", "number", "author", "status", "submitted_at", "reviewer")
    list_filter = ("status", "language")
    search_fields = ("title", "author__username")
    readonly_fields = tuple(field.name for field in PageRevision._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
