from django.contrib import admin

from .models import PremiumNote, PremiumUpload


@admin.register(PremiumNote)
class PremiumNoteAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "updated_at", "created_at")
    search_fields = ("title", "body", "user__username")
    autocomplete_fields = ("user",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(PremiumUpload)
class PremiumUploadAdmin(admin.ModelAdmin):
    list_display = ("original_name", "user", "content_type", "size", "created_at")
    search_fields = ("original_name", "user__username")
    autocomplete_fields = ("user",)
    readonly_fields = ("original_name", "content_type", "size", "created_at")
