from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from urllib.parse import urlsplit

from anbloq.age_label import ADULT_CONTENT_AGE, DEFAULT_CONTENT_AGE, LABEL_LAST_CHANGE
from anbloq.seo import absolute_url, site_url
from discussions.models import Category
from discussions.models.taxonomy import ADULT_FORUM_SLUG

ROBOTS_TXT = """\
User-agent: *
Allow: /

Disallow: /admin/
Disallow: /accounts/
Disallow: /register/
Disallow: /i18n/
Disallow: /library/
Disallow: /billing/
Disallow: /settings/
Disallow: /saved/
Disallow: /notifications/
Disallow: /profile/edit/
Disallow: /blogs/new/
Disallow: /traces/
Disallow: /posts/
Disallow: /search
Disallow: /u/*/follow/
Disallow: /u/*/moderate/
Disallow: /comments/*/report/
Disallow: /comments/*/vote/
Disallow: /blogs/*/edit/
Disallow: /blogs/*/delete/
Disallow: /blogs/*/upvote/
Disallow: /blogs/*/downvote/
Disallow: /blogs/*/save/
Disallow: /blogs/*/report/
Disallow: /blogs/*/poll/
Disallow: /sources/new/
Disallow: /sources/*/edit/
Disallow: /sources/*/delete/
Disallow: /sources/archive/new/
Disallow: /sources/archive/*/discuss/
Disallow: /reviews/new/
Disallow: /reviews/*/edit/
Disallow: /reviews/*/delete/
Disallow: /reviews/*/upvote/
Disallow: /reviews/*/downvote/

Sitemap: {sitemap_url}
"""


@require_GET
def robots_txt(request):
    sitemap_url = absolute_url(request, reverse("sitemap"))
    return HttpResponse(
        ROBOTS_TXT.format(sitemap_url=sitemap_url),
        content_type="text/plain; charset=utf-8",
    )


@require_GET
def age_de_xml(request):
    """Age label for youth protection software (age-de.xml label definition v3.0g).

    A file at AGE_DE_XML_PATH takes precedence, e.g. one issued by a
    self-regulation body; otherwise the label is generated from the live forums.
    """
    path = settings.AGE_DE_XML_PATH
    if path.is_file():
        return HttpResponse(path.read_bytes(), content_type="application/xml; charset=utf-8")

    adult_slugs = [ADULT_FORUM_SLUG, *Category.objects.filter(parent__slug=ADULT_FORUM_SLUG).values_list("slug", flat=True)]
    context = {
        "host": urlsplit(site_url(request)).hostname,
        "last_change": LABEL_LAST_CHANGE,
        "default_age": DEFAULT_CONTENT_AGE,
        "adult_age": ADULT_CONTENT_AGE,
        "adult_paths": [reverse("category", kwargs={"slug": slug}) for slug in adult_slugs],
    }
    return render(request, "discussions/age-de.xml", context, content_type="application/xml; charset=utf-8")
