from django.contrib import admin

from .models import (
    Category,
    Comment,
    CommentImage,
    Post,
    PostImage,
    PostSource,
    SavedPost,
    Tag,
    TraceView,
)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "parent", "sort_order", "is_active")
    list_filter = ("is_active", "parent")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name", "description")


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ("name", "created_at")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)


class PostSourceInline(admin.TabularInline):
    model = PostSource
    extra = 0
    fields = (
        "library_entry",
        "source_url",
        "title",
        "source_platform",
        "note",
        "sort_order",
    )


class PostImageInline(admin.TabularInline):
    model = PostImage
    extra = 0
    fields = (
        "image",
        "thumbnail",
        "alt_text",
        "original_name",
        "width",
        "height",
        "file_size",
        "sort_order",
    )
    readonly_fields = ("original_name", "width", "height", "file_size")


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "author",
        "category",
        "subcategory",
        "post_type",
        "locked",
        "deleted",
        "is_nsfw",
        "removed_reason",
        "created_at",
    )
    list_filter = (
        "post_type",
        "category",
        "subcategory",
        "locked",
        "deleted",
        "is_nsfw",
        "removed_reason",
        "created_at",
    )
    prepopulated_fields = {"slug": ("title",)}
    search_fields = ("title", "content", "author__username")
    autocomplete_fields = ("author", "tags", "upvotes", "downvotes")
    inlines = (PostImageInline, PostSourceInline)


@admin.register(PostImage)
class PostImageAdmin(admin.ModelAdmin):
    list_display = (
        "original_name",
        "post",
        "width",
        "height",
        "file_size",
        "sort_order",
        "created_at",
    )
    search_fields = ("original_name", "alt_text", "post__title")
    autocomplete_fields = ("post",)
    readonly_fields = ("original_name", "width", "height", "file_size", "created_at")


@admin.register(PostSource)
class PostSourceAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "post",
        "library_entry",
        "source_platform",
        "source_url",
        "created_at",
    )
    list_filter = ("source_platform", "created_at")
    search_fields = (
        "title",
        "post__title",
        "source_platform",
        "source_url",
        "note",
        "library_entry__owner__username",
    )
    autocomplete_fields = ("post", "library_entry")
    autocomplete_fields = ("post",)
    readonly_fields = ("created_at",)


class CommentImageInline(admin.TabularInline):
    model = CommentImage
    extra = 0
    fields = ("image", "alt_text", "original_name", "width", "height", "file_size")
    readonly_fields = ("image", "original_name", "width", "height", "file_size")


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    inlines = (CommentImageInline,)
    list_display = (
        "post",
        "author",
        "debate_label",
        "deleted",
        "removed_reason",
        "created_at",
    )
    list_filter = ("debate_label", "deleted", "removed_reason", "created_at")
    search_fields = ("content", "post__title", "author__username")


@admin.register(SavedPost)
class SavedPostAdmin(admin.ModelAdmin):
    list_display = ("user", "post", "created_at")
    search_fields = ("user__username", "post__title")


@admin.register(TraceView)
class TraceViewAdmin(admin.ModelAdmin):
    list_display = ("trace", "viewer", "viewed_at")
    search_fields = ("trace__title", "viewer__username")
    autocomplete_fields = ("trace", "viewer")
    readonly_fields = ("viewed_at",)
