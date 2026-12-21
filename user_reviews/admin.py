from django.contrib import admin

from .models import ReviewVote, UserReview


class ReviewVoteInline(admin.TabularInline):
    model = ReviewVote
    extra = 0
    raw_id_fields = ("voter",)


@admin.register(UserReview)
class UserReviewAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "reviewer",
        "edited",
        "deleted",
        "created_at",
    )
    list_filter = ("edited", "deleted", "created_at")
    search_fields = (
        "title",
        "body",
        "reviewer__username",
    )
    raw_id_fields = ("reviewer",)
    inlines = (ReviewVoteInline,)


@admin.register(ReviewVote)
class ReviewVoteAdmin(admin.ModelAdmin):
    list_display = ("review", "voter", "value", "created_at")
    list_filter = ("value", "created_at")
    search_fields = (
        "review__title",
        "voter__username",
    )
    raw_id_fields = ("review", "voter")
