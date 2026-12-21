from django.contrib import admin

from .models import (
    LibraryBillingCustomer,
    LibraryFile,
    LibraryFolder,
    LibraryShare,
    LibrarySubscription,
    LibraryWebhookEvent,
    UserStorageUsage,
)


@admin.register(LibraryFolder)
class LibraryFolderAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "parent", "is_favorite", "trashed_at", "updated_at")
    list_filter = ("is_favorite", "trashed_at")
    search_fields = ("name", "owner__username")
    raw_id_fields = ("owner", "parent")


@admin.register(LibraryFile)
class LibraryFileAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "folder", "mime_type", "size", "trashed_at")
    list_filter = ("mime_type", "is_favorite", "trashed_at")
    search_fields = ("name", "owner__username", "mime_type")
    raw_id_fields = ("owner", "folder")
    readonly_fields = ("size",)


@admin.register(LibraryShare)
class LibraryShareAdmin(admin.ModelAdmin):
    list_display = ("owner", "folder", "file", "shared_with", "permission", "created_at")
    list_filter = ("permission",)
    search_fields = ("owner__username", "shared_with__username", "folder__name", "file__name")
    raw_id_fields = ("owner", "folder", "file", "shared_with")
    readonly_fields = ("link_token",)


admin.site.register(UserStorageUsage)


@admin.register(LibraryBillingCustomer)
class LibraryBillingCustomerAdmin(admin.ModelAdmin):
    list_display = ("user", "provider_customer_id", "created_at", "updated_at")
    search_fields = ("user__username", "user__email", "provider_customer_id")
    raw_id_fields = ("user",)
    readonly_fields = ("provider_customer_id", "created_at", "updated_at")


@admin.register(LibrarySubscription)
class LibrarySubscriptionAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "plan",
        "status",
        "cancel_at_period_end",
        "current_period_end",
    )
    list_filter = ("plan", "status", "cancel_at_period_end")
    search_fields = (
        "user__username",
        "user__email",
        "provider_subscription_id",
        "price_id",
    )
    raw_id_fields = ("user",)
    readonly_fields = (
        "provider_subscription_id",
        "price_id",
        "provider_event_created_at",
        "created_at",
        "updated_at",
    )


@admin.register(LibraryWebhookEvent)
class LibraryWebhookEventAdmin(admin.ModelAdmin):
    list_display = (
        "provider_event_id",
        "event_type",
        "livemode",
        "received_at",
        "processed_at",
    )
    list_filter = ("event_type", "livemode")
    search_fields = ("provider_event_id", "event_type")
    readonly_fields = (
        "provider_event_id",
        "event_type",
        "livemode",
        "received_at",
        "processed_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
