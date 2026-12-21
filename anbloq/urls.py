"""
URL configuration for anbloq project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
import re

from django.contrib import admin
from django.contrib.auth.views import PasswordResetCompleteView, PasswordResetDoneView
from django.conf import settings
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path, re_path

from accounts.views import (
    AnbloqLoginView,
    AnbloqPasswordResetConfirmView,
    AnbloqPasswordResetView,
)
from anbloq.sitemaps import SITEMAPS
from anbloq.pwa import offline, service_worker, webmanifest
from anbloq.media import serve_public_media
from anbloq.views import age_de_xml, robots_txt
from knowledge.sitemaps import PageSitemap


urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/login/', AnbloqLoginView.as_view(), name='login'),
    path(
        'accounts/password_reset/',
        AnbloqPasswordResetView.as_view(),
        name='password_reset',
    ),
    path(
        'accounts/reset/<uidb64>/<token>/',
        AnbloqPasswordResetConfirmView.as_view(),
        name='password_reset_confirm',
    ),
    path(
        'accounts/password_reset/done/',
        PasswordResetDoneView.as_view(template_name="accounts/password_reset_done.html"),
        name='password_reset_done',
    ),
    path(
        'accounts/reset/done/',
        PasswordResetCompleteView.as_view(template_name="accounts/password_reset_complete.html"),
        name='password_reset_complete',
    ),
    path('accounts/', include('django.contrib.auth.urls')),
    path('billing/', include('billing.urls')),
    path('library/', include('library.urls')),
    path('i18n/', include('django.conf.urls.i18n')),
    path("robots.txt", robots_txt, name="robots_txt"),
    path("age-de.xml", age_de_xml, name="age_de_xml"),
    path("manifest.webmanifest", webmanifest, name="webmanifest"),
    path("sw.js", service_worker, name="service_worker"),
    path("offline/", offline, name="offline"),
    path("sitemap.xml", sitemap, {"sitemaps": SITEMAPS}, name="sitemap"),
    path(
        "sitemaps/pages.xml",
        sitemap,
        {"sitemaps": {"pages": PageSitemap}},
        name="page_sitemap",
    ),
    path('', include('discussions.urls')),
    path('', include('accounts.urls')),
    path('', include('knowledge.urls')),
    path('', include('sources.urls')),
    path('', include('moderation.urls')),
    path('', include('premium_tools.urls')),
    path('reviews/', include('user_reviews.urls')),
]



if settings.SERVE_MEDIA_FILES:
    media_url = settings.MEDIA_URL.lstrip("/")
    urlpatterns += [
        re_path(
            rf"^{re.escape(media_url)}(?P<path>.*)$",
            serve_public_media,
            {"document_root": settings.MEDIA_ROOT},
        )
    ]
