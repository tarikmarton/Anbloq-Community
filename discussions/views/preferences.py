from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .common import GUEST_NSFW_SESSION_KEY


@never_cache
@require_http_methods(["GET", "POST"])
def guest_content_settings(request):
    if request.user.is_authenticated:
        return redirect(f"{reverse('settings')}#safety")

    params = request.POST if request.method == "POST" else request.GET
    next_url = params.get("next", "")
    if not next_url or not url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        next_url = reverse("home")

    error = ""
    if request.method == "POST":
        choice = request.POST.get("visibility")
        if choice not in {"show", "hide"}:
            return HttpResponseBadRequest()
        if choice == "show" and request.POST.get("confirm_adult") != "on":
            error = _("Confirm that you are 18 or older to show NSFW posts.")
        else:
            request.session[GUEST_NSFW_SESSION_KEY] = choice
            request.session.set_expiry(0)
            return redirect(next_url)

    return render(
        request,
        "discussions/guest_content_settings.html",
        {"nsfw_return_url": next_url, "nsfw_error": error},
        status=400 if error else 200,
    )
