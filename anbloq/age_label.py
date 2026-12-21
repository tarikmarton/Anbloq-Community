"""Youth-protection age labels following the age-de.xml label definition (v3.0g).

Youth protection software (e.g. JusProg) reads /age-de.xml and, as instructed
there, the per-page ``X-content-age`` HTTP header and ``age-de-meta-label``.
Anbloq is labelled 16 overall. Pages with adult content — the +18 forum, NSFW
blogs, and every page for readers who chose to see NSFW content — are labelled
18, so filters on a child's device block them.
"""

from datetime import date

DEFAULT_CONTENT_AGE = 16
ADULT_CONTENT_AGE = 18

# Bump when the label structure in templates/age-de.xml changes.
LABEL_LAST_CHANGE = date(2026, 10, 22)


def mark_adult(request):
    """Label the current response as adult content."""
    request.content_age = ADULT_CONTENT_AGE


class ContentAgeMiddleware:
    """Set the per-page age label and send it as the X-content-age header."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.content_age = DEFAULT_CONTENT_AGE
        user = getattr(request, "user", None)
        if user is not None:
            from discussions.views.common import request_shows_nsfw

            if request_shows_nsfw(request):
                request.content_age = ADULT_CONTENT_AGE

        response = self.get_response(request)
        if response.get("Content-Type", "").startswith("text/html"):
            response["X-content-age"] = str(request.content_age)
            if request.content_age == ADULT_CONTENT_AGE:
                response["Cache-Control"] = "private, no-store"
        return response
