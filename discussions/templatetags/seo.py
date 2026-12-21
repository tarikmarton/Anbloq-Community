import json
import re
from html import unescape

from django import template
from django.utils.html import format_html, strip_tags
from django.utils.safestring import mark_safe

register = template.Library()

SITE_SUFFIX = re.compile(r"\s*[·\-–|]\s*Anbloq\s*$")
JSON_SCRIPT_ESCAPES = {ord("<"): "\\u003c", ord(">"): "\\u003e", ord("&"): "\\u0026"}


@register.simple_tag
def json_ld(value):
    payload = json.dumps(value, ensure_ascii=True).translate(JSON_SCRIPT_ESCAPES)
    return format_html('<script type="application/ld+json">{}</script>', mark_safe(payload))


class CaptureNode(template.Node):
    def __init__(self, nodelist, variable_name):
        self.nodelist = nodelist
        self.variable_name = variable_name

    def render(self, context):
        context[self.variable_name] = mark_safe(self.nodelist.render(context).strip())
        return ""


@register.tag
def capture(parser, token):
    """Render the enclosed template (blocks included) into a context variable.

    Usage: {% capture as page_title %}...{% endcapture %}
    """
    bits = token.split_contents()
    if len(bits) != 3 or bits[1] != "as":
        raise template.TemplateSyntaxError("Usage: {% capture as variable_name %}")
    nodelist = parser.parse(("endcapture",))
    parser.delete_first_token()
    return CaptureNode(nodelist, bits[2])


@register.filter
def share_title(value):
    """Drop the trailing site name from a page title for og:title."""
    title = SITE_SUFFIX.sub("", unescape(strip_tags(str(value)))).strip()
    return title or "Anbloq"


@register.filter
def meta_text(value, length=160):
    """Collapse whitespace and tags into a single description line."""
    text = " ".join(unescape(strip_tags(str(value))).split())
    if len(text) <= length:
        return text
    return text[: length - 1].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
