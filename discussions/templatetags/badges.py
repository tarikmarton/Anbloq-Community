"""Team badges precede the permanent Founder-Era seal next to member names."""

from django import template
from django.templatetags.static import static
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _

from accounts.badges import badge_label, visible_member_badges
from accounts.roles import can_manage_posts, platform_role

register = template.Library()
register.filter("platform_role", platform_role)
register.filter("can_manage_posts", can_manage_posts)
register.filter(visible_member_badges)

BADGE_SHAPES = {
    "admin": (
        '<rect class="member-badge__plate" x="1.5" y="1.5" width="17" height="17" rx="4" />'
        '<path class="member-badge__glyph" d="M5.8 7.2 8.8 10l-3 2.8" />'
        '<path class="member-badge__glyph" d="M10.6 13.2h3.6" />'
    ),
    "moderator": (
        '<path class="member-badge__plate" d="M10 1.9 16.4 4.3v5c0 4.1-2.7 7-6.4 8.8-3.7-1.8-6.4-4.7-6.4-8.8v-5Z" />'
        '<path class="member-badge__glyph" d="m7 10 2.1 2.1L13.2 8" />'
    ),
    "founder": (
        '<polygon class="member-badge__plate" points="12,0.8 14.48,2.73 17.6,2.3 18.79,5.21 21.7,6.4 '
        "21.27,9.52 23.2,12 21.27,14.48 21.7,17.6 18.79,18.79 17.6,21.7 14.48,21.27 12,23.2 9.52,21.27 "
        '6.4,21.7 5.21,18.79 2.3,17.6 2.73,14.48 0.8,12 2.73,9.52 2.3,6.4 5.21,5.21 6.4,2.3 9.52,2.73" />'
        '<image href="{mark}" x="6" y="6" width="12" height="12" />'
    ),
}

# The founder seal is drawn on a 24-unit grid; the other badges on 20 units.
BADGE_VIEWBOX = {"founder": "0 0 24 24"}


def badge_info(kind):
    return {
        "admin": (_("Admin Badge"), _("Manages Anbloq and assigns team roles.")),
        "developer": (_("Developer Badge"), _("Develops Anbloq and can manage posts.")),
        "moderator": (_("Moderator Badge"), _("Keeps discussions in order and can manage posts.")),
        "founder": (_("Founder Badge"), _("Joined during Anbloq's founder era.")),
        "verified": (_("Verified Badge"), _("This badge does not verify identity.")),
    }[kind]


@register.simple_tag
def badge(kind):
    label = badge_label(kind)
    name, description = badge_info(kind)
    if kind == "verified":
        icon = format_html(
            '<img class="premium-verification-badge" src="{}" srcset="{} 1x, {} 2x" width="20" height="20" alt="{}" aria-hidden="true" decoding="async">',
            static("discussions/img/verify-20.webp"),
            static("discussions/img/verify-20.webp"), static("discussions/img/verify-40.webp"), label,
        )
    elif kind in {"admin", "developer", "moderator"}:
        icon = format_html(
            '<svg class="member-badge member-badge--{} member-badge--team" viewBox="190 155 650 720" role="img" aria-label="{}" aria-hidden="true">'
            '<title>{}</title><image href="{}" width="1024" height="1024" /></svg>',
            kind, label, name, static("discussions/img/team-badge.png"),
        )
    else:
        shape = BADGE_SHAPES[kind].replace("{mark}", static("discussions/img/logo-32.webp"))
        icon = format_html(
            '<svg class="member-badge member-badge--{}" viewBox="{}" role="img" aria-label="{}" aria-hidden="true">'
            "<title>{}</title>{}</svg>",
            kind, BADGE_VIEWBOX.get(kind, "0 0 20 20"), label, name, mark_safe(shape),
        )
    return format_html(
        '<button class="badge-info-trigger" type="button" title="{}" aria-label="{}" '
        'aria-controls="badge-info-panel" aria-expanded="false" aria-haspopup="dialog" '
        'data-badge-name="{}" data-badge-description="{}">{}</button>',
        name, name, name, description, icon,
    )
