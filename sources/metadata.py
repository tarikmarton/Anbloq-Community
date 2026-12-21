from urllib.parse import urlparse

PLATFORM_HOST_LABELS = {
    "youtube": "YouTube",
    "youtu.be": "YouTube",
    "soundcloud": "SoundCloud",
    "bandcamp": "Bandcamp",
    "archive.org": "archive.org",
    "github": "GitHub",
    "stackoverflow": "Stack Exchange",
    "stackexchange": "Stack Exchange",
    "news.ycombinator": "Hacker News",
    "reddit": "Reddit",
    "bsky": "Bluesky",
    "mastodon": "Mastodon",
    "wikipedia": "Wikipedia",
    "wikimedia": "Wikimedia",
}


def source_platform_from_url(source_url):
    host = urlparse(source_url).netloc.lower().removeprefix("www.")
    if not host:
        return ""

    for host_fragment, label in PLATFORM_HOST_LABELS.items():
        if host_fragment in host:
            return label
    return host.split(".")[0].replace("-", " ").title()
