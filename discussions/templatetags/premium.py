from django import template

from billing.entitlements import user_has_badge, user_has_premium

register = template.Library()


@register.filter
def has_premium(user):
    return user_has_premium(user)


@register.filter
def has_badge(user):
    return user_has_badge(user)
