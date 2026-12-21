from django.urls import path

from . import authoring, views

urlpatterns = [
    path("knowledge/create/", authoring.edit_article, name="create_article"),
    path("knowledge/mine/", authoring.my_articles, name="my_articles"),
    path("knowledge/edit/<int:pk>/", authoring.edit_article, name="edit_article"),
    path(
        "knowledge/revision/<int:pk>/",
        authoring.article_revision,
        name="article_revision",
    ),
    path(
        "knowledge/withdraw/<int:pk>/",
        authoring.withdraw_article,
        name="withdraw_article",
    ),
    path("knowledge/preview/", authoring.preview_article, name="preview_article"),
    path("moderation/knowledge/", authoring.review_articles, name="review_articles"),
    path(
        "moderation/knowledge/<int:pk>/",
        authoring.review_article,
        name="review_article",
    ),
    path(
        "pages/<slug:slug>/history/", authoring.article_history, name="article_history"
    ),
    path("knowledge/", views.knowledge, name="knowledge"),
    path("knowledge/article/", views.knowledge_article, name="knowledge_article"),
    path("knowledge/forums/<slug:slug>/", views.knowledge_forum, name="knowledge_forum"),
    path("knowledge/forums/<slug:slug>/<slug:subject>/", views.knowledge_forum, name="knowledge_subject"),
    path("pages/", views.page_list, name="pages"),
    path("pages/<slug:slug>/", views.page_detail, name="page_detail"),
]
