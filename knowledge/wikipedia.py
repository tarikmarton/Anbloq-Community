import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen
from django.conf import settings

SUPPORTED_LANGUAGES = {code for code, _name in settings.LANGUAGES}
INTRODUCTION_HEADINGS = {
    "en": "Introduction", "de": "Einleitung", "es": "Introducción",
    "fr": "Introduction", "pt": "Introdução", "ru": "Введение",
    "ar": "مقدمة", "hi": "परिचय",
}
IMPORT_VERSION = 3
MAX_ARTICLE_CHARACTERS = 100_000
FETCH_TIMEOUT_SECONDS = 5
EXCLUDED_SECTIONS = {
    "bibliography",
    "einzelnachweise",
    "external links",
    "literatur",
    "references",
    "see also",
    "siehe auch",
    "weblinks",
    "referencias", "bibliografía", "enlaces externos", "véase también",
    "notes et références", "références", "bibliographie", "liens externes", "voir aussi",
    "referências", "bibliografia", "ligações externas", "ver também",
    "примечания", "литература", "ссылки", "см. также",
    "المراجع", "مراجع", "مصادر", "وصلات خارجية", "انظر أيضًا", "انظر أيضا",
    "सन्दर्भ", "संदर्भ", "बाहरी कड़ियाँ", "बाहरी कड़ियां", "इन्हें भी देखें",
}


class WikipediaImportError(Exception):
    """Raised when a Wikipedia article cannot be imported safely."""


def _wikimedia_image(image):
    """Return stable, layout-safe Wikimedia image metadata or empty values."""
    if not isinstance(image, dict):
        return {"url": "", "width": None, "height": None}
    candidate = str((image or {}).get("source") or "").strip()
    try:
        parsed = urlparse(candidate)
    except ValueError:
        parsed = None
    if not parsed or parsed.scheme != "https" or not parsed.hostname:
        return {"url": "", "width": None, "height": None}
    if len(candidate) > 500:
        return {"url": "", "width": None, "height": None}
    if parsed.hostname != "upload.wikimedia.org" and not parsed.hostname.endswith(
        ".wikimedia.org"
    ):
        return {"url": "", "width": None, "height": None}

    def positive_integer(value):
        try:
            number = int(value)
        except (TypeError, ValueError):
            return None
        return number if number > 0 else None

    return {
        "url": candidate,
        "width": positive_integer(image.get("width")),
        "height": positive_integer(image.get("height")),
    }


def _fetch_json(endpoint):
    request = Request(
        endpoint,
        headers={
            "Accept": "application/json",
            "User-Agent": "Anbloq/1.0 (Wikipedia page import)",
        },
    )
    try:
        with urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:
            return json.load(response)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise WikipediaImportError("Wikipedia could not be reached.") from exc


def _article_sections(extract, section_metadata, language):
    section_titles = {
        re.sub(r"<[^>]+>", "", str(section.get("line", ""))).strip(): int(
            section.get("level", 2)
        )
        for section in section_metadata
        if section.get("line")
    }
    introduction_heading = INTRODUCTION_HEADINGS.get(language, "Introduction")
    sections = []
    current_heading = introduction_heading
    current_lines = []

    def append_section():
        body = "\n".join(current_lines).strip()
        if body and current_heading.casefold() not in EXCLUDED_SECTIONS:
            sections.append({"heading": current_heading[:180], "body": body})

    for line in extract[:MAX_ARTICLE_CHARACTERS].splitlines():
        stripped = line.strip()
        if stripped in section_titles:
            append_section()
            current_heading = stripped
            current_lines = []
        else:
            current_lines.append(line)
    append_section()

    if not sections:
        sections.append(
            {
                "heading": introduction_heading,
                "body": extract[:MAX_ARTICLE_CHARACTERS].strip(),
            }
        )
    return sections[:40]


def fetch_wikipedia_summary(title, language):
    language = language if language in SUPPORTED_LANGUAGES else "en"
    normalized_title = title.strip()[:300]
    if not normalized_title:
        raise WikipediaImportError("A Wikipedia title is required.")

    encoded_title = quote(normalized_title.replace(" ", "_"), safe="")
    endpoint = f"https://{language}.wikipedia.org/api/rest_v1/page/summary/{encoded_title}?redirect=true"
    payload = _fetch_json(endpoint)

    canonical_title = str(payload.get("title") or normalized_title).strip()[:300]
    extract = str(payload.get("extract") or "").strip()
    if not extract:
        raise WikipediaImportError("Wikipedia returned no article summary.")

    api_base = f"https://{language}.wikipedia.org/w/api.php"
    full_extract_url = (
        f"{api_base}?action=query&prop=extracts%7Cpageimages&explaintext=1"
        f"&exsectionformat=plain&piprop=thumbnail&pithumbsize=1200&redirects=1"
        f"&format=json&formatversion=2&titles={quote(canonical_title, safe='')}"
    )
    sections_url = (
        f"{api_base}?action=parse&prop=sections&redirects=1&format=json&formatversion=2"
        f"&page={quote(canonical_title, safe='')}"
    )
    full_payload = _fetch_json(full_extract_url)
    section_payload = _fetch_json(sections_url)
    pages = full_payload.get("query", {}).get("pages", [])
    full_extract = str(pages[0].get("extract") or extract).strip() if pages else extract
    image = _wikimedia_image(
        (pages[0].get("thumbnail") if pages else None) or payload.get("thumbnail")
    )
    section_metadata = section_payload.get("parse", {}).get("sections", [])

    source_url = payload.get("content_urls", {}).get("desktop", {}).get("page", "")
    if not source_url.startswith(f"https://{language}.wikipedia.org/"):
        source_url = f"https://{language}.wikipedia.org/wiki/{quote(canonical_title.replace(' ', '_'), safe='')}"

    return {
        "title": canonical_title,
        "summary": str(payload.get("description") or extract.split(". ", 1)[0]).strip(),
        "extract": extract,
        "sections": _article_sections(full_extract, section_metadata, language),
        "source_url": source_url,
        "image_url": image["url"],
        "image_width": image["width"],
        "image_height": image["height"],
        "language": language,
        "import_version": IMPORT_VERSION,
    }
