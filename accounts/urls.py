from django.urls import path

from . import views

urlpatterns = [
    path("accounts/google/", views.google_login, name="google_login"),
    path("accounts/github/", views.github_login, name="github_login"),
    path(
        "accounts/github/callback/",
        views.github_callback,
        name="github_callback",
    ),
    path("register/", views.register, name="register"),
    path(
        "accounts/verify-email/",
        views.verify_email_notice,
        name="verify_email_notice",
    ),
    path(
        "accounts/verify-email/<str:token>/",
        views.verify_email,
        name="verify_email",
    ),
    path("u/<str:username>/", views.profile, name="profile"),
    path("u/<str:username>/follow/", views.toggle_follow, name="toggle_follow"),
    path("profile/edit/", views.edit_profile, name="edit_profile"),
    path("saved/", views.saved_posts, name="saved_posts"),
    path("notifications/", views.notifications, name="notifications"),
    path("notifications/read-all/", views.read_all_notifications, name="read_all_notifications"),
    path("notifications/<int:pk>/open/", views.open_notification, name="open_notification"),
    path("settings/", views.settings_view, name="settings"),
    path("content/categories/", views.guest_category_settings, name="guest_category_settings"),
    path("settings/delete-account/", views.delete_account_view, name="delete_account"),
]
