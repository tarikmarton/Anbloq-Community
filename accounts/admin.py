from django.contrib import admin

from .models import Follow, GitHubIdentity, GoogleIdentity, Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "display_name",
        "role",
        "location",
        "updated_at",
    )
    exclude = ("theme_preference",)
    search_fields = ("user__username", "display_name", "bio", "location")
    list_filter = ("role",)

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return fields if request.user.is_superuser else (*fields, "role")


@admin.register(Follow)
class FollowAdmin(admin.ModelAdmin):
    list_display = ("follower", "following", "created_at")
    search_fields = ("follower__username", "following__username")


@admin.register(GoogleIdentity)
class GoogleIdentityAdmin(admin.ModelAdmin):
    list_display = ("user", "email", "created_at", "updated_at")
    search_fields = ("user__username", "user__email", "email", "subject")
    readonly_fields = ("subject", "created_at", "updated_at")


@admin.register(GitHubIdentity)
class GitHubIdentityAdmin(admin.ModelAdmin):
    list_display = ("user", "login", "email", "created_at", "updated_at")
    search_fields = ("user__username", "user__email", "email", "login", "subject")
    readonly_fields = ("subject", "created_at", "updated_at")
