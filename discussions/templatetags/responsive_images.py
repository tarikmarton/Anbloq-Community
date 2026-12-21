from django import template

from anbloq.image_variants import IMAGE_WIDTHS, image_width_url

register = template.Library()


@register.filter
def image_width(url, width):
    return image_width_url(url, int(width))


@register.simple_tag
def feed_image_sources(image):
    url = image.image.url
    if image_width_url(url, 320) == url:
        return ""
    widths = [width for width in IMAGE_WIDTHS if width <= image.width]
    sources = [f"{image_width_url(url, width)} {width}w" for width in widths]
    if image.width < 960 and image.width not in widths:
        sources.append(f"{url} {image.width}w")
    return ", ".join(sources)


@register.simple_tag
def feed_image_sizes(image):
    # The CSS caps covers at 32rem wide and 12rem tall. Include the aspect
    # ratio so a landscape cover shown at ~335px does not request a 960px file.
    width_rem = min(32, image.width * 12 / max(image.height, 1))
    limit = f"{width_rem:.2f}rem, {image.width}px"
    return f"(max-width: 600px) min(calc(100vw - 4rem), {limit}), min({limit})"
