from django import template

register = template.Library()


@register.filter
def accessible_widget(field):
    attrs = {}
    descriptions = []

    if field.id_for_label:
        if field.help_text:
            descriptions.append(f"{field.id_for_label}-help")
        if field.errors:
            descriptions.append(f"{field.id_for_label}-errors")

    if descriptions:
        existing = field.field.widget.attrs.get("aria-describedby")
        attrs["aria-describedby"] = " ".join(value for value in [existing, *descriptions] if value)

    if field.errors:
        attrs["aria-invalid"] = "true"

    return field.as_widget(attrs=attrs)
