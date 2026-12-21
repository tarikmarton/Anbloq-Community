from django import template


register = template.Library()


@register.simple_tag(takes_context=True)
def library_query(context, **updates):
    request = context["request"]
    query = request.GET.copy()
    for key, value in updates.items():
        if value in (None, ""):
            query.pop(key, None)
        else:
            query[key] = value
    encoded = query.urlencode()
    return f"{request.path}?{encoded}" if encoded else request.path
