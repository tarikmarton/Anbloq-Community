from django.contrib import admin

from .models import Report, SafetyStatus, SitePolicy


@admin.register(SafetyStatus)
class SafetyStatusAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "show_nsfw",
        "is_banned",
        "ban_reason",
        "banned_until",
        "updated_at",
    )
    list_filter = ("show_nsfw", "is_banned", "ban_reason")
    search_fields = ("user__username", "ban_note")
    autocomplete_fields = ("user", "banned_by")
    exclude = ("has_confirmed_age", "age_confirmed_at")
    readonly_fields = ("updated_at",)


@admin.register(SitePolicy)
class SitePolicyAdmin(admin.ModelAdmin):
    list_display = ("key", "title", "published", "updated_at")
    list_filter = ("published", "key")
    search_fields = ("title", "body")
    readonly_fields = ("updated_at",)


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("target_type", "reason", "status", "reporter", "created_at")
    list_filter = ("target_type", "reason", "status", "created_at")
    search_fields = ("detail", "reporter__username", "post__title", "comment__content")
    autocomplete_fields = ("reporter", "post", "comment")
