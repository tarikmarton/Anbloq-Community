from django.urls import path

from . import views

urlpatterns = [
    path("moderation/posts/", views.manage_posts, name="manage_posts"),
    path("moderation/posts/<int:pk>/", views.moderate_post, name="moderate_post"),
    path("archive/user-graveyard/", views.user_graveyard, name="user_graveyard"),
    path("about/", views.about_page, name="about"),
    path("impressum/", views.legal_page, {"key": "imprint"}, name="imprint"),
    path("rechtliches/", views.legal_documents_page, name="legal"),
    path("datenschutz/", views.privacy_page, name="privacy"),
    path("nutzungsbedingungen/", views.terms_page, name="terms"),
    path("comments/<int:pk>/report/", views.report_comment, name="report_comment"),
    path("u/<str:username>/moderate/", views.moderate_user, name="moderate_user"),
]
