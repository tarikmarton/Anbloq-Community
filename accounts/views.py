import base64
import hashlib
import json
import logging
import secrets
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.views import (
    LoginView,
    PasswordResetConfirmView,
    PasswordResetView,
)
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from google.auth import exceptions as google_auth_exceptions
from google.auth.transport import requests as google_auth_requests
from google.oauth2 import id_token

from billing.entitlements import subscription_for_user
from billing.models import BillingCustomer
from discussions.models import (
    Category,
    Comment,
    Post,
    SavedPost,
)
from discussions.views.common import (
    active_trace_groups,
    post_queryset,
    request_shows_nsfw,
)
from moderation.forms import SafetySettingsForm
from moderation.models import SafetyStatus
from sources.models import SourceLibraryEntry

from anbloq.age_label import mark_adult
from anbloq.ratelimit import RateLimitMixin, ratelimit
from anbloq.seo import absolute_url

from .deletion import delete_account, running_paid_subscriptions
from .forms import (
    AccountDeletionForm,
    AccountSettingsForm,
    CategoryPreferencesForm,
    AppearanceSettingsForm,
    ProfileBadgeSettingsForm,
    ProfileForm,
    ProfileSettingsForm,
    RegistrationForm,
)
from .models import Follow, GitHubIdentity, GoogleIdentity
from .notifications import visible_notifications
from .category_preferences import GUEST_CATEGORY_SESSION_KEY, filter_category_posts, hidden_category_slugs
from .verification import (
    ExpiredVerificationLink,
    InvalidVerificationLink,
    mark_email_unverified,
    mark_email_verified,
    send_verification_email,
    user_email_verified,
    user_for_verification_token,
    verification_enabled,
)


def _safe_login_redirect(request, candidate=""):
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return reverse("home")


def external_identity_context(request):
    client_id = settings.GOOGLE_IDENTITY_CLIENT_ID
    next_url = _safe_login_redirect(
        request,
        request.GET.get("next") or request.POST.get("next", ""),
    )
    return {
        "google_identity_enabled": bool(client_id),
        "google_identity_client_id": client_id,
        "google_identity_login_uri": absolute_url(request, reverse("google_login")),
        "google_identity_return_path": next_url if next_url != reverse("home") else "",
        "github_identity_enabled": bool(
            settings.GITHUB_OAUTH_CLIENT_ID and settings.GITHUB_OAUTH_CLIENT_SECRET
        ),
        "github_identity_login_uri": (
            f"{reverse('github_login')}?{urlencode({'next': next_url})}"
        ),
    }


# Kept as a small compatibility seam for existing tests and integrations.
google_identity_context = external_identity_context


class AnbloqLoginView(RateLimitMixin, LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True
    ratelimit_scope = "login"

    def get_ratelimit_identity(self, request):
        username = (request.POST.get("username") or "").strip().lower()
        return f"user:{username}" if username else ""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(external_identity_context(self.request))
        return context


class AnbloqPasswordResetView(RateLimitMixin, PasswordResetView):
    template_name = "accounts/password_reset_form.html"
    email_template_name = "accounts/email/password_reset.txt"
    html_email_template_name = "accounts/email/password_reset.html"
    subject_template_name = "accounts/email/password_reset_subject.txt"
    ratelimit_scope = "password_reset"

    def form_valid(self, form):
        if settings.SITE_URL:
            origin = urlsplit(settings.SITE_URL)
            self.extra_email_context = {"domain": origin.netloc, "protocol": origin.scheme}
        try:
            return super().form_valid(form)
        except (OSError, ValueError):
            logging.getLogger(__name__).exception("Password reset email could not be delivered.")
            return HttpResponseRedirect(self.get_success_url())

    def get_ratelimit_identity(self, request):
        email = (request.POST.get("email") or "").strip().lower()
        return f"email:{email}" if email else ""


class AnbloqPasswordResetConfirmView(RateLimitMixin, PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    ratelimit_scope = "password_reset"


def verify_google_identity_token(credential):
    return id_token.verify_oauth2_token(
        credential,
        google_auth_requests.Request(),
        settings.GOOGLE_IDENTITY_CLIENT_ID,
    )


def _new_pseudonymous_username():
    while True:
        username = f"member-{secrets.token_hex(5)}"
        if not User.objects.filter(username=username).exists():
            return username


def _confirm_matching_provider_email(user, provider_email):
    # Google and GitHub only hand out verified addresses. When that address is
    # the account email, it needs no separate confirmation link.
    if user.email and user.email.lower() == provider_email.lower():
        mark_email_verified(user)


def _login_page_redirect(next_url):
    return redirect(f"{reverse('login')}?{urlencode({'next': next_url})}")


def _github_json(url, *, data=None, token=""):
    headers = {
        "Accept": "application/json",
        "User-Agent": "Anbloq/1.0 (GitHub sign-in)",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(
        url,
        data=urlencode(data).encode() if data is not None else None,
        headers=headers,
        method="POST" if data is not None else "GET",
    )
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def fetch_github_identity(code, code_verifier, redirect_uri):
    token_data = _github_json(
        "https://github.com/login/oauth/access_token",
        data={
            "client_id": settings.GITHUB_OAUTH_CLIENT_ID,
            "client_secret": settings.GITHUB_OAUTH_CLIENT_SECRET,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        },
    )
    access_token = str(token_data.get("access_token", "")).strip()
    if not access_token:
        raise ValueError("GitHub returned no access token.")

    user_data = _github_json("https://api.github.com/user", token=access_token)
    emails = _github_json("https://api.github.com/user/emails", token=access_token)
    verified_emails = [
        item
        for item in emails
        if isinstance(item, dict) and item.get("verified") and item.get("email")
    ]
    primary = next((item for item in verified_emails if item.get("primary")), None)
    email = str((primary or (verified_emails[0] if verified_emails else {})).get("email", ""))
    subject = str(user_data.get("id", "")).strip()
    if not subject or not email:
        raise ValueError("GitHub did not return a verified identity.")
    return {
        "subject": subject,
        "email": email.strip().lower(),
        "login": str(user_data.get("login", "")).strip()[:255],
    }


@require_GET
@ratelimit("oauth", methods=("GET",))
def github_login(request):
    next_url = _safe_login_redirect(request, request.GET.get("next", ""))
    if not settings.GITHUB_OAUTH_CLIENT_ID or not settings.GITHUB_OAUTH_CLIENT_SECRET:
        messages.error(request, _("GitHub sign-in is not configured."))
        return _login_page_redirect(next_url)

    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).rstrip(b"=").decode()
    request.session["github_oauth"] = {
        "state": state,
        "verifier": verifier,
        "next": next_url,
        "link_user_id": request.user.pk if request.user.is_authenticated else None,
    }
    callback = absolute_url(request, reverse("github_callback"))
    query = urlencode(
        {
            "client_id": settings.GITHUB_OAUTH_CLIENT_ID,
            "redirect_uri": callback,
            "scope": "user:email",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "allow_signup": "true",
        }
    )
    return redirect(f"https://github.com/login/oauth/authorize?{query}")


@require_GET
@ratelimit("oauth", methods=("GET",))
def github_callback(request):
    oauth = request.session.pop("github_oauth", {})
    next_url = _safe_login_redirect(request, oauth.get("next", ""))
    state = request.GET.get("state", "")
    if not oauth or not state or not secrets.compare_digest(state, oauth.get("state", "")):
        return HttpResponseBadRequest(_("This GitHub sign-in request could not be verified."))

    code = request.GET.get("code", "")
    if not code:
        messages.error(request, _("GitHub sign-in was canceled."))
        return _login_page_redirect(next_url)

    callback = absolute_url(request, reverse("github_callback"))
    try:
        identity_data = fetch_github_identity(code, oauth["verifier"], callback)
    except (OSError, ValueError, json.JSONDecodeError):
        messages.error(request, _("GitHub sign-in failed. Try again."))
        return _login_page_redirect(next_url)

    link_user_id = oauth.get("link_user_id")
    if link_user_id and request.user.is_authenticated and request.user.pk == link_user_id:
        subject_owner = GitHubIdentity.objects.filter(
            subject=identity_data["subject"]
        ).exclude(user=request.user).exists()
        if subject_owner:
            messages.error(request, _("This GitHub identity is linked to another account."))
            return redirect("settings")
        GitHubIdentity.objects.update_or_create(
            user=request.user,
            defaults=identity_data,
        )
        _confirm_matching_provider_email(request.user, identity_data["email"])
        messages.success(request, _("GitHub sign-in connected."))
        return redirect("settings")

    with transaction.atomic():
        identity = (
            GitHubIdentity.objects.select_for_update()
            .select_related("user")
            .filter(subject=identity_data["subject"])
            .first()
        )
        if identity:
            user = identity.user
            identity.email = identity_data["email"]
            identity.login = identity_data["login"]
            identity.save(update_fields=["email", "login", "updated_at"])
        else:
            if User.objects.filter(email__iexact=identity_data["email"]).exists():
                messages.error(
                    request,
                    _(
                        "An Anbloq account already uses this email. Log in with its existing method instead."
                    ),
                )
                return _login_page_redirect(next_url)
            user = User.objects.create_user(
                username=_new_pseudonymous_username(),
                email=identity_data["email"],
                password=None,
            )
            GitHubIdentity.objects.create(user=user, **identity_data)
        _confirm_matching_provider_email(user, identity_data["email"])

    if not user.is_active:
        messages.error(request, _("This account is inactive."))
        return _login_page_redirect(next_url)
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    messages.success(request, _("Signed in with GitHub."))
    return redirect(next_url)


@csrf_exempt
@require_POST
@ratelimit("oauth")
def google_login(request):
    next_url = _safe_login_redirect(
        request, request.POST.get("state") or request.GET.get("next", ""),
    )
    if not settings.GOOGLE_IDENTITY_CLIENT_ID:
        messages.error(request, _("Google sign-in is not configured."))
        return _login_page_redirect(next_url)

    csrf_cookie = request.COOKIES.get("g_csrf_token", "")
    csrf_body = request.POST.get("g_csrf_token", "")
    if (
        not csrf_cookie
        or not csrf_body
        or not secrets.compare_digest(csrf_cookie, csrf_body)
    ):
        return HttpResponseBadRequest(
            _("This Google sign-in request could not be verified.")
        )

    credential = request.POST.get("credential", "")
    try:
        identity_data = verify_google_identity_token(credential)
    except (ValueError, google_auth_exceptions.GoogleAuthError):
        messages.error(request, _("Google sign-in failed. Try again."))
        return _login_page_redirect(next_url)

    subject = str(identity_data.get("sub", "")).strip()
    email = str(identity_data.get("email", "")).strip().lower()
    if not subject or not email or identity_data.get("email_verified") is not True:
        messages.error(request, _("Google did not verify this email address."))
        return _login_page_redirect(next_url)

    if request.user.is_authenticated:
        subject_owner = GoogleIdentity.objects.filter(subject=subject).exclude(
            user=request.user
        ).exists()
        if subject_owner:
            messages.error(request, _("This Google identity is linked to another account."))
            return redirect("settings")
        GoogleIdentity.objects.update_or_create(
            user=request.user,
            defaults={"subject": subject, "email": email},
        )
        _confirm_matching_provider_email(request.user, email)
        messages.success(request, _("Google sign-in connected."))
        return redirect("settings")

    with transaction.atomic():
        google_identity = (
            GoogleIdentity.objects.select_for_update()
            .select_related("user")
            .filter(subject=subject)
            .first()
        )

        if google_identity:
            user = google_identity.user
            if google_identity.email != email:
                google_identity.email = email
                google_identity.save(update_fields=["email", "updated_at"])
        else:
            if User.objects.filter(email__iexact=email).exists():
                messages.error(
                    request,
                    _(
                        "An Anbloq account already uses this email. Log in with your password instead."
                    ),
                )
                return _login_page_redirect(next_url)

            user = User.objects.create_user(
                username=_new_pseudonymous_username(),
                email=email,
                password=None,
            )
            google_identity = GoogleIdentity.objects.create(
                user=user,
                subject=subject,
                email=email,
            )
        _confirm_matching_provider_email(user, email)

    if not user.is_active:
        messages.error(request, _("This account is inactive."))
        return _login_page_redirect(next_url)

    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    messages.success(request, _("Signed in with Google."))
    return redirect(next_url)


@ratelimit("register", methods=("POST",))
def register(request):
    if request.user.is_authenticated:
        return redirect("home")

    if request.method == "POST":
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            if not verification_enabled():
                messages.success(request, _("Welcome to Anbloq."))
            elif send_verification_email(request, user):
                messages.success(
                    request,
                    _(
                        "Welcome to Anbloq. We sent a confirmation link to %(email)s. Confirm it to start publishing."
                    )
                    % {"email": user.email},
                )
            else:
                messages.warning(
                    request,
                    _(
                        "Welcome to Anbloq. The confirmation email could not be sent. Request a new link below."
                    ),
                )
                return redirect("verify_email_notice")
            return redirect("home")
    else:
        form = RegistrationForm()

    context = {"form": form}
    context.update(external_identity_context(request))
    return render(request, "registration/register.html", context)


def profile(request, username):
    profile_user = get_object_or_404(
        User.objects.select_related("profile__badge_preference", "billing_customer__subscription"),
        username=username,
    )
    include_nsfw = request_shows_nsfw(request)
    visible_posts = post_queryset(include_nsfw=include_nsfw, request=request)
    visible_profile_posts = visible_posts.filter(author=profile_user)
    posts = visible_profile_posts[:20]

    # Optimize: Combine follower/following counts in single query using aggregate
    relationship_stats = Follow.objects.filter(
        Q(follower=profile_user) | Q(following=profile_user)
    ).aggregate(
        followers_count=Count('id', filter=Q(following=profile_user)),
        following_count=Count('id', filter=Q(follower=profile_user)),
    )
    followers_count = relationship_stats['followers_count']
    following_count = relationship_stats['following_count']

    # Optimize: Combine post and comment counts in single queries using aggregate
    post_stats = Post.objects.filter(
        author=profile_user, deleted=False
    ).exclude(post_type=Post.PostType.TRACE).aggregate(
        total_posts=Count('id')
    )
    total_posts = post_stats['total_posts']

    total_comments = Comment.objects.filter(
        author=profile_user, deleted=False, post__deleted=False
    ).aggregate(
        total_comments=Count('id')
    )['total_comments']

    # Optimize: Use .order_by().first() for safe earliest/latest queries
    oldest_post = (
        visible_profile_posts
        .order_by("created_at")
        .first()
    )

    oldest_comment = (
        Comment.objects.filter(author=profile_user, deleted=False, post__in=visible_posts.values("pk"))
        .select_related("post")
        .order_by("created_at")
        .first()
    )

    most_active_category = (
        Category.objects.filter(
            posts__author=profile_user,
            posts__deleted=False,
            posts__in=visible_profile_posts.values("pk"),
        )
        .exclude(posts__post_type=Post.PostType.TRACE)
        .annotate(
            user_post_count=Count(
                "posts",
                filter=Q(posts__author=profile_user, posts__deleted=False)
                & ~Q(posts__post_type=Post.PostType.TRACE),
            )
        )
        .order_by("-user_post_count", "name")
        .first()
    )
    is_following = (
        request.user.is_authenticated
        and Follow.objects.filter(
            follower=request.user, following=profile_user
        ).exists()
    )
    profile_sources = SourceLibraryEntry.objects.filter(owner=profile_user)
    if request.user != profile_user:
        profile_sources = profile_sources.filter(
            visibility=SourceLibraryEntry.Visibility.PUBLIC
        )
    # Optimize: Count during queryset evaluation
    profile_sources_list = profile_sources[:6]
    profile_source_count = profile_sources.count()
    show_sources_tab = request.user == profile_user or profile_source_count > 0
    profile_tab = (
        "sources"
        if show_sources_tab and request.GET.get("tab") == "sources"
        else "blogs"
    )
    context = {
        "profile_user": profile_user,
        "posts": posts,
        "followers_count": followers_count,
        "following_count": following_count,
        "total_posts": total_posts,
        "total_comments": total_comments,
        "oldest_post": oldest_post,
        "oldest_comment": oldest_comment,
        "most_active_category": most_active_category,
        "is_following": is_following,
        "profile_sources": profile_sources_list,
        "profile_source_count": profile_source_count,
        "show_sources_tab": show_sources_tab,
        "profile_tab": profile_tab,
        "profile_trace_groups": active_trace_groups(
            request,
            include_nsfw,
            author=profile_user,
        ),
    }
    return render(request, "accounts/profile.html", context)


@login_required
def edit_profile(request):
    if request.method == "POST":
        form = ProfileForm(
            request.POST,
            request.FILES,
            instance=request.user.profile,
            user=request.user,
        )
        if form.is_valid():
            form.save()
            messages.success(request, _("Profile updated."))
            return redirect(request.user.profile.get_absolute_url())
    else:
        form = ProfileForm(instance=request.user.profile, user=request.user)

    return render(request, "accounts/profile_form.html", {"form": form})


@require_GET
def verify_email(request, token):
    try:
        user = user_for_verification_token(token)
    except ExpiredVerificationLink:
        status = "expired"
    except InvalidVerificationLink:
        status = "invalid"
    else:
        if user_email_verified(user):
            status = "already_verified"
        else:
            mark_email_verified(user)
            status = "verified"
    return render(
        request,
        "accounts/verify_email.html",
        {"status": status},
        status=400 if status in {"expired", "invalid"} else 200,
    )


def _verification_resend_identity(request):
    return f"user:{request.user.pk}"


@login_required
@ratelimit("verification_email", identity=_verification_resend_identity)
def verify_email_notice(request):
    verified = user_email_verified(request.user)
    if request.method == "POST":
        if verified:
            messages.info(request, _("Your email address is already confirmed."))
        elif send_verification_email(request, request.user):
            messages.success(
                request,
                _("A new confirmation link is on its way to %(email)s.")
                % {"email": request.user.email},
            )
        else:
            messages.error(
                request,
                _("The confirmation email could not be sent. Try again later."),
            )
        return redirect("verify_email_notice")
    return render(
        request,
        "accounts/verify_email_notice.html",
        {"email_verified": verified},
    )


@never_cache
@require_http_methods(["GET", "POST"])
def guest_category_settings(request):
    if request.user.is_authenticated:
        return redirect(f"{reverse('settings')}#categories")
    form = CategoryPreferencesForm(
        request.POST if request.method == "POST" else None,
        initial={"hidden_category_slugs": list(hidden_category_slugs(request))},
    )
    if request.method == "POST" and form.is_valid():
        request.session[GUEST_CATEGORY_SESSION_KEY] = form.cleaned_data["hidden_category_slugs"]
        request.session.set_expiry(0)
        messages.success(request, _("Category filters saved."))
        return redirect("guest_category_settings")
    return render(request, "accounts/category_preferences.html", {"category_form": form})


@login_required
def settings_view(request):
    profile = request.user.profile
    section = request.POST.get("section") if request.method == "POST" else None
    safety_status, was_created = SafetyStatus.objects.get_or_create(user=request.user)
    account_form = AccountSettingsForm(instance=request.user)
    appearance_form = AppearanceSettingsForm(instance=profile, user=request.user)
    profile_form = ProfileSettingsForm(instance=profile, user=request.user)
    badge_form = ProfileBadgeSettingsForm(profile, request.POST if section == "profile_badges" else None)
    safety_form = SafetySettingsForm(instance=safety_status)
    category_form = CategoryPreferencesForm(instance=profile)

    if request.method == "POST":
        if section == "account":
            previous_email = request.user.email.lower()
            account_form = AccountSettingsForm(request.POST, instance=request.user)
            if account_form.is_valid():
                user = account_form.save()
                email_changed = user.email.lower() != previous_email
                if email_changed:
                    mark_email_unverified(user)
                if email_changed and verification_enabled():
                    if send_verification_email(request, user):
                        messages.success(
                            request,
                            _(
                                "Account settings saved. Confirm the link we sent to %(email)s to keep publishing."
                            )
                            % {"email": user.email},
                        )
                    else:
                        messages.warning(
                            request,
                            _(
                                "Account settings saved, but the confirmation email could not be sent."
                            ),
                        )
                        return redirect("verify_email_notice")
                else:
                    messages.success(request, _("Account settings saved."))
                return redirect("settings")
        elif section == "appearance":
            appearance_form = AppearanceSettingsForm(
                request.POST, instance=profile, user=request.user
            )
            if appearance_form.is_valid():
                appearance_form.save()
                messages.success(request, _("Appearance settings saved."))
                return redirect("settings")
        elif section == "profile":
            profile_form = ProfileSettingsForm(
                request.POST, request.FILES, instance=profile, user=request.user
            )
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, _("Profile settings saved."))
                return redirect("settings")
        elif section == "profile_badges":
            if badge_form.is_valid():
                badge_form.save()
                messages.success(request, _("Badge visibility saved."))
                return redirect(f"{reverse('settings')}#profile-badges")
        elif section == "categories":
            category_form = CategoryPreferencesForm(request.POST, instance=profile)
            if category_form.is_valid():
                category_form.save()
                messages.success(request, _("Category filters saved."))
                return redirect(f"{reverse('settings')}#categories")
        elif section == "safety":
            safety_form = SafetySettingsForm(request.POST, instance=safety_status)
            if safety_form.is_valid():
                safety_form.save()
                messages.success(request, _("Safety settings saved."))
                return redirect("settings")
        else:
            messages.error(request, _("Choose a settings section to update."))

    context = {
        "account_form": account_form,
        "appearance_form": appearance_form,
        "profile_form": profile_form,
        "badge_form": badge_form,
        "safety_form": safety_form,
        "category_form": category_form,
        "deletion_form": AccountDeletionForm(user=request.user),
        "subscription": subscription_for_user(request.user),
        "has_billing_account": BillingCustomer.objects.filter(user=request.user).exists(),
        "running_paid_subscriptions": running_paid_subscriptions(request.user),
        "google_identity_connected": GoogleIdentity.objects.filter(user=request.user).exists(),
        "github_identity_connected": GitHubIdentity.objects.filter(user=request.user).exists(),
        **external_identity_context(request),
    }
    return render(request, "accounts/settings.html", context)


@login_required
def saved_posts(request):
    saved = (
        SavedPost.objects.filter(user=request.user, post__deleted=False)
        .exclude(post__post_type=Post.PostType.TRACE)
        .select_related(
            "post",
            "post__author",
            "post__author__profile__badge_preference",
            "post__author__billing_customer__subscription",
            "post__category",
            "post__subcategory",
        )
        .prefetch_related(
            "post__tags", "post__upvotes", "post__downvotes", "post__comments"
        )
    )
    saved = filter_category_posts(saved, request, "post__")
    if not request_shows_nsfw(request):
        saved = saved.filter(post__is_nsfw=False)
    return render(request, "accounts/saved_posts.html", {"saved_posts": saved})


@login_required
@require_GET
@never_cache
def notifications(request):
    inbox = visible_notifications(request).select_related("actor__profile", "post", "comment")
    unread_only = request.GET.get("filter") == "unread"
    if unread_only:
        inbox = inbox.filter(read_at__isnull=True)
    if request.GET.get("preview") == "1":
        entries = list(inbox[:6])
        template_name = "accounts/components/notification_preview.html"
        context = {"notifications": entries}
    else:
        entries = Paginator(inbox, 25).get_page(request.GET.get("page"))
        template_name = "accounts/notifications.html"
        context = {"notification_page": entries, "unread_only": unread_only}
    if any(notification.post and notification.post.is_nsfw for notification in entries):
        mark_adult(request)
    return render(request, template_name, context)


@login_required
@require_POST
def open_notification(request, pk):
    notification = get_object_or_404(visible_notifications(request).select_related("post", "actor"), pk=pk)
    visible_notifications(request).filter(pk=notification.pk, read_at__isnull=True).update(read_at=timezone.now())
    return redirect(notification.get_target_url())


@login_required
@require_POST
def read_all_notifications(request):
    now = timezone.now()
    visible_notifications(request).filter(read_at__isnull=True, created_at__lte=now).update(read_at=now)
    return redirect("notifications")


@require_POST
@login_required
def toggle_follow(request, username):
    profile_user = get_object_or_404(User, username=username)
    if profile_user == request.user:
        messages.info(request, _("You cannot follow yourself."))
        return redirect(profile_user.profile.get_absolute_url())

    follow, created = Follow.objects.get_or_create(
        follower=request.user, following=profile_user
    )
    if not created:
        follow.delete()

    return redirect(profile_user.profile.get_absolute_url())


@login_required
@require_POST
def delete_account_view(request):
    if running_paid_subscriptions(request.user):
        messages.error(
            request,
            _("Cancel your running subscriptions before deleting your account."),
        )
        return redirect(f"{reverse('settings')}#delete-account")

    form = AccountDeletionForm(request.POST, user=request.user)
    if not form.is_valid():
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
        return redirect(f"{reverse('settings')}#delete-account")

    user = request.user
    logout(request)
    delete_account(user, delete_content=form.cleaned_data["delete_content"])
    messages.success(request, _("Your account was deleted."))
    return redirect("home")
