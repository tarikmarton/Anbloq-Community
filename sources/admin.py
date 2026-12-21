from django.contrib import admin

from .models import (
    ExternalCommentReference,
    ExternalImportRule,
    ExternalImportRun,
    ExternalSource,
    ExternalThread,
    SourceLibraryEntry,
)


@admin.register(ExternalSource)
class ExternalSourceAdmin(admin.ModelAdmin):
    list_display = ("name", "default_import_method", "active", "updated_at")
    list_filter = ("default_import_method", "active")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name", "homepage_url", "default_license_note")


@admin.register(SourceLibraryEntry)
class SourceLibraryEntryAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "site_name", "visibility", "created_at")
    list_filter = ("visibility", "site_name", "created_at")
    search_fields = ("title", "url", "site_name", "note", "owner__username")
    autocomplete_fields = ("owner",)
    readonly_fields = ("site_name", "created_at", "updated_at")


@admin.register(ExternalImportRule)
class ExternalImportRuleAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "source",
        "active",
        "daily_limit",
        "min_external_score",
        "min_comment_count",
        "last_run_at",
    )
    list_filter = ("source", "active", "category")
    search_fields = ("name", "query")
    autocomplete_fields = ("source", "category", "subcategory", "tags")
    readonly_fields = ("created_at", "updated_at", "last_run_at")


@admin.register(ExternalImportRun)
class ExternalImportRunAdmin(admin.ModelAdmin):
    list_display = (
        "rule",
        "status",
        "started_at",
        "finished_at",
        "candidates_found",
        "created_count",
        "skipped_count",
    )
    list_filter = ("status", "started_at", "rule__source")
    search_fields = ("rule__name", "error_message")
    readonly_fields = (
        "started_at",
        "finished_at",
        "candidates_found",
        "created_count",
        "skipped_count",
        "error_message",
    )


@admin.register(ExternalThread)
class ExternalThreadAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "platform",
        "status",
        "review_status",
        "import_method",
        "archive_score",
        "published_at",
        "last_seen_at",
    )
    list_filter = (
        "platform",
        "status",
        "review_status",
        "import_method",
        "category",
        "created_at",
    )
    search_fields = (
        "title",
        "short_excerpt",
        "author_handle",
        "source_url",
        "external_id",
    )
    autocomplete_fields = (
        "source",
        "category",
        "subcategory",
        "tags",
        "discussion_post",
        "created_by",
        "import_rule",
        "import_run",
    )
    readonly_fields = ("created_at", "updated_at")


@admin.register(ExternalCommentReference)
class ExternalCommentReferenceAdmin(admin.ModelAdmin):
    list_display = ("thread", "author_handle", "status", "published_at", "created_at")
    list_filter = ("status", "created_at")
    search_fields = (
        "external_id",
        "parent_external_id",
        "author_handle",
        "short_excerpt",
        "source_url",
    )
    autocomplete_fields = ("thread",)
