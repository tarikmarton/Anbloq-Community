from django.conf import settings
from django.db.models import Prefetch

from .models import Category
from billing.entitlements import subscription_for_user, user_has_premium
from accounts.roles import can_manage_posts
from accounts.category_preferences import filter_categories
from .views.common import GUEST_NSFW_SESSION_KEY


def navigation(request):
    primary_categories = filter_categories(Category.objects.filter(
        parent__isnull=True,
        is_active=True,
        knowledge_forum__isnull=True,
    ), request).prefetch_related(
        Prefetch(
            "children",
            queryset=filter_categories(Category.objects.filter(is_active=True), request),
        )
    )

    guest_choice = request.session.get(GUEST_NSFW_SESSION_KEY)
    match = request.resolver_match
    return {
        "knowledge_active": bool(match and match.url_name in {
            "knowledge", "knowledge_forum", "knowledge_article", "pages", "page_detail", "create_article",
            "edit_article", "my_articles", "article_revision", "article_history", "review_articles", "review_article",
        }),
        "guest_shows_nsfw": not request.user.is_authenticated and guest_choice == "show",
        "primary_categories": sorted(
            primary_categories,
            key=lambda category: str(category.localized_name).casefold(),
        ),
        "premium_sales_enabled": settings.PREMIUM_SALES_ENABLED,
        "current_subscription": subscription_for_user(request.user),
        "user_has_premium": user_has_premium(request.user),
        "can_manage_posts": can_manage_posts(request.user),
    }
