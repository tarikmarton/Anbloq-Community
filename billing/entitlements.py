from .models import BillingCustomer, Subscription


def subscription_for_user(user):
    if not getattr(user, "is_authenticated", False):
        return None
    try:
        return user.billing_customer.subscription
    except (BillingCustomer.DoesNotExist, Subscription.DoesNotExist):
        return None


def user_has_premium(user):
    if getattr(user, "is_authenticated", False) and getattr(user, "is_superuser", False):
        return True

    subscription = subscription_for_user(user)
    return bool(subscription and subscription.grants_premium)


def user_has_badge(user):
    if getattr(user, "is_authenticated", False) and getattr(user, "is_superuser", False):
        return True

    subscription = subscription_for_user(user)
    return bool(subscription and subscription.grants_badge)
