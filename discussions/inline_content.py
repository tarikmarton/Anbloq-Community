"""Portable text references for inline uploads and legacy attachments."""
import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from .editor_media import MEDIA_MARKUP_PATTERN, media_kind

UPLOAD_URL = re.compile(r'upload:(new-[1-9][0-9]{0,12})')
LINKS = re.compile(r'`[^`\n]+`|(?<!!)\[(?P<label>[^\[\]\n]{1,500})\]\((?P<url>https?://[^()\s]{1,2048})\)', re.I)
MEDIA = re.compile(r'`[^`\n]+`|' + MEDIA_MARKUP_PATTERN)


def text_matches(pattern, content):
    """Match the same non-code text that the body renderer interprets."""
    in_code = False
    offset = 0
    for line in str(content or '').splitlines(keepends=True):
        stripped = line.strip()
        if in_code:
            if stripped == '```':
                in_code = False
        elif re.fullmatch(r'```[A-Za-z0-9_+-]{0,30}', stripped):
            in_code = True
        else:
            yield from pattern.finditer(content, offset, offset + len(line))
        offset += len(line)


def media_references(content):
    return (match for match in text_matches(MEDIA, content) if match.group('media'))


def replace_media(content, replace):
    parts, position = [], 0
    for match in media_references(content):
        parts.extend([content[position:match.start()], replace(match)])
        position = match.end()
    return ''.join([*parts, content[position:]])


def inline_enabled(form):
    return form.has_text_editor and form.is_bound and form.data.get('inline_editor') in {'1', 'true', 'True', 'on'}


def markup_label(value):
    return str(value or '').replace('[', '(').replace(']', ')').replace('\n', ' ').replace('\r', ' ')[:300]


def markup_url(value):
    return str(value).replace('(', '%28').replace(')', '%29')


def body_links(content):
    """Ignore code examples when deriving the structured source list."""
    for match in text_matches(LINKS, str(content or '')):
        if match.group('url'):
            yield match.group('url'), match.group('label')


def content_with_attachments(content, images=(), sources=()):
    """Make old attachments readable in the body without rewriting history."""
    content = str(content or '')
    image_urls = {match.group('media_url') for match in media_references(content)}
    source_urls = {markup_url(url) for url, _ in body_links(content)}
    extra = []
    for image in images:
        if image.image.url not in image_urls:
            extra.append(f'![{markup_label(image.alt_text)}]({image.image.url})')
    for source in sources:
        if markup_url(source.source_url) not in source_urls:
            extra.append(f'[{markup_label(source.title or source.source_url)}]({markup_url(source.source_url)})')
            if source.note:
                extra.append(source.note)
    return '\n\n'.join([part for part in [content, *extra] if part])


def upload_keys(form, count):
    if not inline_enabled(form):
        return []
    keys = [key for key in form.data.get('image_upload_keys', '').split(',') if key]
    if len(keys) != count or len(set(keys)) != count or any(not UPLOAD_URL.fullmatch('upload:' + key) for key in keys):
        raise ValidationError(_("The new image order could not be read. Select the images again."))
    return keys


def inline_image_plan(content, existing, processed, maximum):
    old = {image.image.url: image for image in existing}
    new = {image.upload_key: image for image in processed}
    plan, seen, kept, alt_texts = [], set(), set(), {}
    for match in media_references(content):
        url, label = match.group('media_url'), match.group('media_text')
        if url in seen:
            continue
        seen.add(url)
        if url.startswith('upload:'):
            key = UPLOAD_URL.fullmatch(url)
            if not key or key.group(1) not in new:
                raise ValidationError(_("The new image order could not be read. Select the images again."))
            item = new[key.group(1)]
            item.alt_text = label
            plan.append(('new', item))
        elif url in old:
            item = old[url]
            kept.add(item.pk)
            alt_texts[item.pk] = item.alt_text if label == markup_label(item.alt_text) else label
            plan.append(('existing', item))
    local_urls = {m.group('media_url') for m in media_references(content)
                  if m.group('media_url').startswith('upload:') or media_kind(m.group('media_url')) == 'image'}
    if len(local_urls) > maximum:
        raise ValidationError(_("You can add up to %(count)s images.") % {'count': maximum})
    return plan, {image.pk for image in existing} - kept, alt_texts


def resolve_uploads(content, urls):
    def replace(match):
        pending = UPLOAD_URL.fullmatch(match.group('media_url'))
        if pending:
            return f'![{match.group("media_text")}]({urls[pending.group(1)]})'
        return match.group(0)
    return replace_media(content, replace)


def estimated_content_length(content):
    # Reserve enough room for the final protected-media URL, even on a new post.
    placeholder = '/media/posts/99999999999999999999/images/display/' + 'f' * 32 + '.webp'
    return len(replace_media(content, lambda m: f'![{m.group("media_text")}]({placeholder})'
                             if UPLOAD_URL.fullmatch(m.group('media_url')) else m.group(0)))
