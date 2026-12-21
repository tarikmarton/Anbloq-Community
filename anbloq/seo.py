"""Canonical URLs, language variants and host redirects for search engines.

Pages are served in the browser's language on their plain URL. For crawlers,
every page also exists as an explicit language variant (``?lang=de``) that is
announced with hreflang links, and the plain URL acts as ``x-default``.
"""

from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.http import HttpResponsePermanentRedirect, HttpResponseRedirect
from django.utils import translation

LANGUAGE_PARAM = "lang"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}
SOCIAL_LOCALES = {
    "en": "en_US", "de": "de_DE", "es": "es_ES", "fr": "fr_FR",
    "pt": "pt_PT", "ru": "ru_RU", "ar": "ar_AR", "hi": "hi_IN",
}


def supported_languages():
    return [code for code, _name in settings.LANGUAGES]


def requested_language(request):
    """Return the language explicitly requested via ?lang=, if supported."""
    language = request.GET.get(LANGUAGE_PARAM, "").strip().lower()
    return language if language in supported_languages() else ""


def site_url(request):
    """The public origin used for canonical and absolute URLs."""
    if settings.SITE_URL:
        return settings.SITE_URL
    return f"{request.scheme}://{request.get_host()}"


def absolute_url(request, path):
    return f"{site_url(request)}{path}"


def _page_number(request):
    try:
        number = int(request.GET.get("page", "1"))
    except ValueError:
        return 1
    return number if number > 1 else 1


def _query(page, language=""):
    params = []
    if page > 1:
        params.append(("page", page))
    if language:
        params.append((LANGUAGE_PARAM, language))
    return f"?{urlencode(params)}" if params else ""


def seo_context(request):
    """Template context for canonical links and hreflang alternates.

    Only the page number and an explicit language survive in the canonical
    query, so sorting and filter variants consolidate on one URL.
    """
    page = _page_number(request)
    switch_query = request.GET.copy()
    switch_query.pop(LANGUAGE_PARAM, None)
    switch_next = request.path
    if switch_query:
        switch_next += f"?{switch_query.urlencode()}"
    return {
        "site_url": site_url(request),
        "source_url": settings.SOURCE_URL,
        "social_locale": SOCIAL_LOCALES.get(translation.get_language(), "en_US"),
        "language_switch_next": switch_next,
        "canonical_query": _query(page, requested_language(request)),
        "hreflang_alternates": [
            {"code": code, "query": _query(page, code)} for code in supported_languages()
        ],
        "hreflang_default_query": _query(page),
    }


class SiteUrlSitemap(Sitemap):
    """Sitemap that lists URLs on SITE_URL instead of the requesting host."""

    def get_domain(self, site=None):
        if settings.SITE_URL:
            return urlsplit(settings.SITE_URL).netloc
        return super().get_domain(site)

    def get_protocol(self, protocol=None):
        if settings.SITE_URL:
            return urlsplit(settings.SITE_URL).scheme
        return super().get_protocol(protocol)


class QueryLanguageMiddleware:
    """Activate the language given in ?lang= after LocaleMiddleware ran."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        language = requested_language(request)
        if language:
            translation.activate(language)
            request.LANGUAGE_CODE = language
        return self.get_response(request)


class CanonicalHostMiddleware:
    """Redirect public hosts to SITE_URL; beta redirects remain temporary.

    Enabled with ANBLOQ_CANONICAL_REDIRECT. Local hosts are left alone so
    container health checks keep working.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if settings.SITE_URL and settings.CANONICAL_REDIRECT and request.method in {"GET", "HEAD"}:
            host = request.get_host().split(":")[0].lower()
            if host not in LOCAL_HOSTS and host != urlsplit(settings.SITE_URL).hostname:
                target = f"{settings.SITE_URL}{request.get_full_path()}"
                if urlsplit(settings.SITE_URL).hostname.startswith("beta."):
                    response = HttpResponseRedirect(target)
                    response["Cache-Control"] = "no-store"
                    return response
                return HttpResponsePermanentRedirect(target)
        return self.get_response(request)
