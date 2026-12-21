from django import template
from django.conf import settings
from django.utils import timezone

from accounts.badges import is_founder

register = template.Library()
register.filter(is_founder)


@register.simple_tag
def founder_era_open():
    return timezone.localdate() <= settings.FOUNDER_ERA_UNTIL


@register.simple_tag
def founder_era_until():
    return settings.FOUNDER_ERA_UNTIL
