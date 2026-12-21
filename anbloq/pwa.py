"""Installable web app: manifest, service worker, and offline page.

The service worker only caches a static offline page and its stylesheet. It
never caches regular pages, so no personal content stays on the device.
"""

import hashlib

from django.http import JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.utils.translation import get_language, get_language_bidi
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET

THEME_COLOR = "#030405"


@require_GET
def webmanifest(request):
    manifest = {
        "id": reverse("home"),
        "name": "Anbloq",
        "short_name": "Anbloq",
        "description": _(
            "Anbloq is a durable archive-first discussion platform for politics, technology, gaming, movies and television, internet culture, and music."
        ),
        "lang": get_language(),
        "dir": "rtl" if get_language_bidi() else "ltr",
        "start_url": reverse("home"),
        "scope": "/",
        "display": "standalone",
        "background_color": THEME_COLOR,
        "theme_color": THEME_COLOR,
        "categories": ["news", "social"],
        "icons": [
            {"src": static("discussions/img/app-icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": static("discussions/img/app-icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": static("discussions/img/app-icon-maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    response = JsonResponse(manifest, json_dumps_params={"ensure_ascii": False})
    response["Content-Type"] = "application/manifest+json; charset=utf-8"
    return response


@require_GET
def service_worker(request):
    precache = [
        reverse("offline"),
        static("discussions/css/site.css"),
        static("discussions/img/icon.png"),
    ]
    context = {
        "precache": precache,
        "offline_url": reverse("offline"),
        "cache_version": hashlib.sha256("|".join(precache).encode()).hexdigest()[:10],
    }
    response = render(request, "discussions/pwa/sw.js", context, content_type="application/javascript; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    return response


@require_GET
def offline(request):
    return render(request, "discussions/pwa/offline.html", {"theme_color": THEME_COLOR})
