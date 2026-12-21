from django.urls import path

from . import views
from .models import ReviewVote

app_name = "user_reviews"

urlpatterns = [
    path("", views.review_index, name="index"),
    path("new/", views.create_review, name="create"),
    path("<int:pk>/edit/", views.edit_review, name="edit"),
    path("<int:pk>/delete/", views.delete_review, name="delete"),
    path(
        "<int:pk>/upvote/",
        views.toggle_vote,
        {"value": ReviewVote.Value.UP},
        name="upvote",
    ),
    path(
        "<int:pk>/downvote/",
        views.toggle_vote,
        {"value": ReviewVote.Value.DOWN},
        name="downvote",
    ),
]
