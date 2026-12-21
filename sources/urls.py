from django.urls import path

from . import views

urlpatterns = [
    path("sources/", views.source_library, name="source_library"),
    path(
        "sources/u/<str:username>/",
        views.source_library,
        name="user_source_library",
    ),
    path("sources/new/", views.create_library_source, name="create_library_source"),
    path(
        "sources/<int:pk>/edit/",
        views.edit_library_source,
        name="edit_library_source",
    ),
    path(
        "sources/<int:pk>/delete/",
        views.delete_library_source,
        name="delete_library_source",
    ),
    path("sources/archive/", views.external_sources, name="external_sources"),
    path(
        "sources/archive/new/",
        views.create_external_source,
        name="create_external_source",
    ),
    path(
        "sources/archive/<int:pk>/discuss/",
        views.start_external_discussion,
        name="start_external_discussion",
    ),
]
