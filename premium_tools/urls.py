from django.urls import path

from . import views

urlpatterns = [
    path("premium/uploads/<int:pk>/download/", views.download_premium_upload, name="download_premium_upload"),
    path("premium/library/", views.premium_library, name="premium_library"),
    path(
        "premium/notes/<int:pk>/delete/",
        views.delete_premium_note,
        name="delete_premium_note",
    ),
    path(
        "premium/uploads/<int:pk>/delete/",
        views.delete_premium_upload,
        name="delete_premium_upload",
    ),
]
