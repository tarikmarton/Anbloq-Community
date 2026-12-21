"""Allow only provider-hosted raster images in post text, never arbitrary HTML/URLs."""
import re
from urllib.parse import urlsplit

EMOTE_ID = r'(?:[a-fA-F0-9]{24}|[0-9A-HJKMNP-TV-Z]{26})'
EMOTE_PATH = re.compile(rf'/emote/{EMOTE_ID}/[1-4]x(?:_static)?\.(?:webp|avif|png|gif)')
GIF_HOSTS = {'media.giphy.com', 'i.giphy.com', *(f'media{i}.giphy.com' for i in range(5))}
GIF_PATH = re.compile(r'/(?:media/)?[A-Za-z0-9_./=-]+\.(?:gif|webp)')
MEDIA_MARKUP_PATTERN = r'(?P<media>!\[(?P<media_text>[^\[\]\n]{0,300})\]\((?P<media_url>[^()\s]{1,2048})\))'
MEDIA_MARKUP = re.compile(MEDIA_MARKUP_PATTERN)
LOCAL_IMAGE_PATH = re.compile(r'/media/(?:posts/[0-9]+/images/(?:display|feed)|comments/[0-9]+)/[a-f0-9]{32}\.(?:webp|gif)')


def media_kind(url):
    if not url or len(url) > 2048 or re.search(r'[\s\x00-\x1f\x7f\\()]', url):
        return None
    try:
        parsed = urlsplit(url)
        if not parsed.scheme and not parsed.netloc and not parsed.query and not parsed.fragment and LOCAL_IMAGE_PATH.fullmatch(parsed.path):
            return 'image'
        if parsed.scheme != 'https' or parsed.username or parsed.password or parsed.fragment or parsed.port:
            return None
        if parsed.netloc == 'cdn.7tv.app' and EMOTE_PATH.fullmatch(parsed.path):
            return 'emote'
        if parsed.netloc in GIF_HOSTS and GIF_PATH.fullmatch(parsed.path) and '..' not in parsed.path:
            return 'gif'
    except ValueError:
        pass
    return None
