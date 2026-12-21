from django.urls import path

from . import views


app_name = "library"

urlpatterns = [
    path("", views.index, name="index"),
    path("folder/<uuid:folder_id>/", views.index, name="folder"),
    path("notes/new/", views.note_editor, name="create_note"),
    path("folder/<uuid:folder_id>/notes/new/", views.note_editor, name="create_note_in_folder"),
    path("file/<uuid:file_id>/edit/", views.note_editor, name="edit_note"),
    path("folders/new/", views.create_folder, name="create_folder"),
    path("upload/", views.upload, name="upload"),
    path("item/<str:kind>/<uuid:pk>/rename/", views.rename_item, name="rename"),
    path("item/<str:kind>/<uuid:pk>/move/", views.move_library_item, name="move"),
    path("item/<str:kind>/<uuid:pk>/trash/", views.trash_library_item, name="trash"),
    path(
        "item/<str:kind>/<uuid:pk>/restore/",
        views.restore_library_item,
        name="restore",
    ),
    path(
        "item/<str:kind>/<uuid:pk>/delete/",
        views.delete_library_item,
        name="delete",
    ),
    path(
        "item/<str:kind>/<uuid:pk>/favorite/",
        views.toggle_favorite,
        name="favorite",
    ),
    path("item/<str:kind>/<uuid:pk>/share/", views.share_item, name="share"),
    path(
        "item/<str:kind>/<uuid:pk>/share/revoke/",
        views.revoke_link,
        name="revoke_link",
    ),
    path("file/<uuid:file_id>/", views.preview, name="preview"),
    path("file/<uuid:file_id>/stream/", views.stream, name="stream"),
    path("file/<uuid:file_id>/download/", views.download, name="download"),
    path("s/<uuid:token>/", views.shared, name="shared"),
    path(
        "s/<uuid:token>/folder/<uuid:folder_id>/",
        views.shared,
        name="shared_folder",
    ),
    path(
        "s/<uuid:token>/file/<uuid:file_id>/",
        views.shared_preview,
        name="shared_preview",
    ),
    path(
        "s/<uuid:token>/file/<uuid:file_id>/stream/",
        views.shared_stream,
        name="shared_stream",
    ),
    path(
        "s/<uuid:token>/file/<uuid:file_id>/download/",
        views.shared_download,
        name="shared_download",
    ),
]
