"""Small, escaped Markdown subset shared by published posts and editor previews."""

import html
import re
from urllib.parse import urlsplit

from django import template
from django.template.loader import render_to_string
from django.utils.html import conditional_escape, escape, format_html
from django.utils.safestring import mark_safe
from django.utils.text import Truncator

from ..hashtags import HASHTAG_PATTERN
from ..editor_media import MEDIA_MARKUP, MEDIA_MARKUP_PATTERN, media_kind
from ..inline_content import UPLOAD_URL, content_with_attachments, media_references, replace_media
from ..preview_layout import place_preview_cards

register = template.Library()

# Delimiter bodies are bounded and exclude their own delimiters. In particular,
# link labels cannot nest brackets, avoiding pathological backtracking on UGC.
INLINE = re.compile(
    r"(?P<code>`(?P<code_text>[^`\n]+)`)|" + MEDIA_MARKUP_PATTERN + r"|"
    r"(?P<link>\[(?P<link_text>[^\[\]\n]{1,500})\]\((?P<link_url>[^()\s]{1,2048})\))|"
    r"(?P<autolink>(?<![\w@])(?i:https?://|www\.)[^\s<>\"'`]+)|"
    r"(?P<strong_em>\*\*\*(?P<strong_em_text>[^*\n]+)\*\*\*)|"
    r"(?P<strong>\*\*(?P<strong_text>(?:[^*\n]|\*(?!\*)|\*(?=\*\*(?!\*)))+?)\*\*(?!\*))|"
    r"(?P<strike>~~(?P<strike_text>[^~\n]+)~~)|"
    r"(?P<em>(?<!\*)\*(?P<em_text>[^*\n]+)\*(?!\*))"
)


def link_hashtags(escaped, tag_urls):
    if not tag_urls:
        return escaped

    def replace(match):
        url = tag_urls.get(match.group(1).strip("-").lower())
        if not url:
            return match.group(0)
        return format_html('<a class="hashtag" href="{}">{}</a>', url, match.group(0))

    return HASHTAG_PATTERN.sub(replace, escaped)


def safe_link_url(value):
    value = html.unescape(value).strip()
    if not value or re.search(r"[\x00-\x20\x7f\\]", value):
        return None
    if value.startswith("#") or (value.startswith("/") and not value.startswith("//")):
        return value
    try:
        parts = urlsplit(value)
        if parts.scheme in {"http", "https"} and parts.hostname and parts.username is None and parts.password is None:
            return value
    except ValueError:
        pass
    return None


def render_inline(value, tag_urls=None, depth=0, allow_links=True, image_info=None, link_urls=None):
    value = str(value)
    if depth >= 4:
        return str(link_hashtags(escape(value), tag_urls))
    pieces = []
    position = 0
    for match in INLINE.finditer(value):
        pieces.append(str(link_hashtags(escape(value[position:match.start()]), tag_urls)))
        if match.group("code"):
            pieces.append(str(format_html("<code>{}</code>", match.group("code_text"))))
        elif match.group("media"):
            url = match.group('media_url')
            label = match.group('media_text')
            kind = media_kind(url) if allow_links else None
            if kind == 'emote':
                pieces.append(str(format_html(
                    '<img class="post-emote" src="{}" alt="{}" title="{}" width="32" height="32" '
                    'loading="lazy" decoding="async" referrerpolicy="no-referrer">', url, label, label,
                )))
            elif kind == 'gif':
                pieces.append(str(format_html(
                    '<span class="post-gif"><img src="{}" alt="{}" loading="lazy" decoding="async" '
                    'referrerpolicy="no-referrer"><a class="post-gif__credit" href="https://giphy.com/" '
                    'target="_blank" rel="nofollow ugc noopener noreferrer">GIPHY</a></span>', url, label,
                )))
            elif kind == 'image':
                size = (image_info or {}).get(url)
                dimensions = format_html(' width="{}" height="{}"', *size) if size else ''
                pieces.append(str(format_html(
                    '<a class="post-image-link" href="{}" target="_blank" rel="noopener noreferrer">'
                    '<img class="post-inline-image" src="{}" alt="{}"{} loading="lazy" decoding="async"></a>',
                    url, url, label, mark_safe(dimensions),
                )))
            elif allow_links and UPLOAD_URL.fullmatch(url):
                pieces.append(str(format_html(
                    '<span class="post-inline-image--pending" data-inline-upload="{}" data-inline-alt="{}">{}</span>',
                    url.removeprefix('upload:'), label, label,
                )))
            else:
                pieces.append(str(escape(match.group(0))))
        elif match.group("strong_em"):
            content = render_inline(match.group("strong_em_text"), tag_urls, depth + 1, allow_links, image_info, link_urls)
            pieces.append(f"<strong><em>{content}</em></strong>")
        elif match.group("link"):
            url = safe_link_url(match.group("link_url")) if allow_links else None
            if url:
                if link_urls is not None and urlsplit(url).scheme in {'http', 'https'}:
                    link_urls.append(url)
                label = render_inline(match.group("link_text"), depth=depth + 1, allow_links=False)
                pieces.append(str(format_html(
                    '<a href="{}" target="_blank" rel="nofollow ugc noopener noreferrer">{}</a>',
                    url, mark_safe(label),
                )))
            else:
                pieces.append(str(escape(match.group(0))))
        elif match.group('autolink'):
            label = match.group('autolink').rstrip('.,!?:;*~')
            for opening, closing in [('(', ')'), ('[', ']'), ('{', '}')]:
                while label.endswith(closing) and label.count(closing) > label.count(opening):
                    label = label[:-1]
            url = safe_link_url('https://' + label if label.lower().startswith('www.') else label) if allow_links else None
            if url and len(url) <= 2048:
                if link_urls is not None:
                    link_urls.append(url)
                pieces.append(str(format_html(
                    '<a href="{}" target="_blank" rel="nofollow ugc noopener noreferrer">{}</a>{}',
                    url, label, match.group(0)[len(label):],
                )))
            else:
                pieces.append(str(escape(match.group(0))))
        else:
            kind = next(kind for kind in ("strong", "strike", "em") if match.group(kind))
            tag = "del" if kind == "strike" else kind
            content = render_inline(match.group(f"{kind}_text"), tag_urls, depth + 1, allow_links, image_info, link_urls)
            pieces.append(f"<{tag}>{content}</{tag}>")
        position = match.end()
    pieces.append(str(link_hashtags(escape(value[position:]), tag_urls)))
    return "".join(pieces)


@register.filter
def post_excerpt(value):
    """Short card preview with a bounded number of remote media requests."""
    remaining = {'gif': 3, 'emote': 6}

    def limit_media(match):
        kind = media_kind(match.group('media_url'))
        if kind in remaining and remaining[kind]:
            remaining[kind] -= 1
            return match.group(0)
        if kind or UPLOAD_URL.fullmatch(match.group('media_url')):
            return ''
        return match.group('media_text')

    content = str(value or '')
    cutoff = 2000
    # A long provider URL crossing the text limit must not leak half a marker.
    for match in media_references(content):
        if match.start() < cutoff < match.end():
            cutoff = match.start()
            break
        if match.start() >= cutoff:
            break
    snippet = replace_media(content[:cutoff], limit_media)
    return mark_safe(Truncator(post_format(snippet)).words(60, html=True))


@register.simple_tag
def feed_preview(value):
    rendered = post_excerpt(value)
    total_gifs = sum(media_kind(match.group('media_url')) == 'gif' for match in media_references(str(value or '')))
    return {
        'html': rendered,
        'hidden_gifs': max(0, total_gifs - rendered.count('<span class="post-gif">')),
    }


@register.filter
def post_format(value, tags=None, images=None, *, link_urls=None):
    """Render text, never raw HTML, with a deliberately limited set of tags."""
    tag_urls = {tag.name.lower(): tag.get_absolute_url() for tag in tags or []}
    image_info = {image.image.url: (image.width, image.height) for image in images or []}
    blocks, paragraph, list_items, quote_lines, code_lines = [], [], [], [], []
    media_items = []
    list_type = None
    code_language = None
    def inline(text):
        return render_inline(text, tag_urls, image_info=image_info, link_urls=link_urls)

    def flush_paragraph():
        if paragraph:
            blocks.append("<p>" + "<br>".join(inline(line) for line in paragraph) + "</p>")
            paragraph.clear()

    def flush_list():
        nonlocal list_type
        if list_items:
            items = "".join(f"<li>{inline(item)}</li>" for item in list_items)
            blocks.append(f"<{list_type}>{items}</{list_type}>")
            list_items.clear()
            list_type = None

    def flush_quote():
        if quote_lines:
            blocks.append("<blockquote>" + "<br>".join(inline(line) for line in quote_lines) + "</blockquote>")
            quote_lines.clear()

    def flush_media():
        if media_items:
            rendered = ''.join(inline(item) for item in media_items)
            if len(media_items) > 1:
                blocks.append(f'<div class="post-media-row">{rendered}</div>')
            else:
                blocks.append(f'<p>{rendered}</p>')
            media_items.clear()

    def flush_blocks():
        flush_paragraph()
        flush_list()
        flush_quote()
        flush_media()

    def flush_code():
        nonlocal code_language
        attribute = f' class="language-{code_language}"' if code_language else ""
        blocks.append(f"<pre><code{attribute}>{escape(chr(10).join(code_lines))}</code></pre>")
        code_lines.clear()
        code_language = None

    for line in str(value or "").splitlines():
        stripped = line.strip()
        if code_language is not None:
            if stripped == "```":
                flush_code()
            else:
                code_lines.append(line)
            continue
        fence = re.fullmatch(r"```([A-Za-z0-9_+-]{0,30})", stripped)
        if fence:
            flush_blocks()
            code_language = fence.group(1)
            continue
        if not stripped:
            # Blank lines separate prose, but consecutive standalone media can
            # share a row without changing the stored text or insertion order.
            flush_paragraph()
            flush_list()
            flush_quote()
            continue

        media = list(MEDIA_MARKUP.finditer(stripped))
        if media and not MEDIA_MARKUP.sub('', stripped).strip() and all(
            media_kind(item.group('media_url')) in {'gif', 'image'}
            or UPLOAD_URL.fullmatch(item.group('media_url')) for item in media
        ):
            flush_paragraph()
            flush_list()
            flush_quote()
            media_items.extend(item.group(0) for item in media)
            continue

        heading = re.match(r"^(#{1,3})\s+(.+)$", stripped)
        unordered = re.match(r"^[-*]\s+(.+)$", stripped)
        ordered = re.match(r"^\d{1,9}[.)]\s+(.+)$", stripped)
        quote = re.match(r"^>\s?(.*)$", stripped)
        if heading:
            flush_blocks()
            level = len(heading.group(1)) + 1
            blocks.append(f"<h{level}>{inline(heading.group(2))}</h{level}>")
        elif re.fullmatch(r"-{3,}|\*{3,}", stripped):
            flush_blocks()
            blocks.append("<hr>")
        elif unordered or ordered:
            flush_media()
            flush_paragraph()
            flush_quote()
            kind = "ul" if unordered else "ol"
            if list_type and list_type != kind:
                flush_list()
            list_type = kind
            list_items.append((unordered or ordered).group(1))
        elif quote:
            flush_media()
            flush_paragraph()
            flush_list()
            quote_lines.append(quote.group(1))
        else:
            flush_media()
            flush_list()
            flush_quote()
            paragraph.append(line)

    if code_language is not None:
        flush_code()
    flush_blocks()
    return mark_safe("\n".join(blocks))


@register.filter
def content_body(item):
    images = list(item.images.all())
    sources = item.sources.all() if hasattr(item, 'sources') else []
    tags = item.tags.all() if hasattr(item, 'tags') else None
    rendered = post_format(content_with_attachments(item.content, images, sources), tags, images)
    return with_link_previews(rendered, item)


def content_links(content):
    """Use exactly the same links as the body, excluding code and image markers."""
    urls = []
    post_format(content, link_urls=urls)
    return list(dict.fromkeys(urls))


@register.inclusion_tag('discussions/components/link_previews.html')
def link_previews(post):
    if post.deleted or not getattr(post, 'show_link_previews', False):
        return {}
    from django.urls import reverse
    return {'previews': [
        {'url': url, 'domain': urlsplit(url).hostname,
         'endpoint': reverse('post_link_preview', kwargs={'slug': post.slug})}
        for url in content_links(post.content) if url not in post.link_preview_exclusions
    ]}


@register.filter
def with_link_previews(rendered, post):
    rendered = conditional_escape(rendered)
    cards = {
        preview['url']: render_to_string('discussions/components/link_previews.html', {'previews': [preview]})
        for preview in link_previews(post).get('previews', [])
    }
    if not cards:
        return rendered
    return mark_safe(place_preview_cards(rendered, cards))
