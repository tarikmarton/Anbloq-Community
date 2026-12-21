"""One HTML allowlist for storage, previews, moderation and public articles."""

import re
from html import escape
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import nh3
from django.conf import settings
from django.utils.safestring import mark_safe

EDITORIAL_FIGURE = re.compile(r"/static/(knowledge/figures/[a-z0-9-]+\.webp)")
ARTICLE_PATH = re.compile(r"/pages/[a-z0-9][a-z0-9_-]{0,159}/")
LANGUAGE_TAG = re.compile(r"[a-z]{2,3}(?:-[a-zA-Z0-9]{2,8}){0,2}")

TAGS = {
    "p",
    "br",
    "h2",
    "h3",
    "h4",
    "strong",
    "em",
    "u",
    "s",
    "sub",
    "sup",
    "ul",
    "ol",
    "li",
    "blockquote",
    "pre",
    "code",
    "hr",
    "a",
    "img",
    "figure",
    "figcaption",
    "mark",
    "table",
    "caption",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
    "cite",
}


def safe_web_url(value):
    try:
        parsed = urlsplit(value)
        return (
            parsed.scheme in {"http", "https"}
            and bool(parsed.hostname)
            and not parsed.username
            and not parsed.password
            and not any(ord(char) < 33 for char in value)
        )
    except ValueError:
        return False


def _attribute(tag, name, value):
    if tag == "img" and name == "src" and EDITORIAL_FIGURE.fullmatch(value):
        return value
    if tag == "a" and name == "href" and ARTICLE_PATH.fullmatch(value):
        return value
    if name == "hreflang":
        return value if LANGUAGE_TAG.fullmatch(value) else None
    if name in {"href", "src", "data-source-url"}:
        return value if safe_web_url(value) and len(value) <= 2000 else None
    if name in {"width", "height"}:
        return value if value.isdecimal() and len(value) <= 4 and 1 <= int(value) <= 4096 else None
    if name in {"colspan", "rowspan", "start"}:
        return value if value.isdecimal() and 1 <= int(value) <= 100 else None
    if name == "scope":
        return value if value in {"row", "col", "rowgroup", "colgroup"} else None
    if name == "data-source-title":
        return value[:300]
    return value


def clean_article_html(value):
    return nh3.clean(
        value,
        tags=TAGS,
        clean_content_tags={"script", "style", "iframe", "object", "svg", "math"},
        attributes={
            "a": {"href", "hreflang", "title"},
            "img": {"src", "alt", "title", "width", "height"},
            "th": {"colspan", "rowspan", "scope"},
            "td": {"colspan", "rowspan"},
            "ol": {"start"},
            "cite": {"data-source-url", "data-source-title"},
        },
        attribute_filter=_attribute,
        url_schemes={"http", "https"},
        link_rel="nofollow ugc noopener noreferrer",
        strip_comments=True,
        set_tag_attribute_values={
            "img": {"loading": "lazy", "referrerpolicy": "no-referrer"}
        },
    )


class ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.text = []
        self.headings = []
        self.references = []
        self.heading = None
        self.citation = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and ARTICLE_PATH.fullmatch(attrs.get("href", "")):
            attrs.pop("rel", None)
        if tag == "img" and (figure := EDITORIAL_FIGURE.fullmatch(attrs.get("src", ""))):
            attrs["src"] = urljoin(settings.STATIC_URL, figure[1])
        if tag == "cite":
            url = attrs.get("data-source-url", "")
            self.citation = True
            if safe_web_url(url):
                index = len(self.references) + 1
                self.references.append(
                    {
                        "number": index,
                        "url": url,
                        "title": attrs.get("data-source-title") or url,
                    }
                )
                self.parts.append(
                    f'<sup id="reference-{index}"><a href="#source-{index}">[{index}]</a></sup>'
                )
            return
        if tag in {"h2", "h3", "h4"}:
            key = f"chapter-{len(self.headings) + 1}"
            self.heading = {
                "id": key,
                "heading": "",
                "level": int(tag[1]),
                "number": len(self.headings) + 1,
            }
            self.headings.append(self.heading)
            attrs["id"] = key
        attributes = "".join(
            f' {escape(key)}="{escape(value, quote=True)}"'
            for key, value in attrs.items()
        )
        self.parts.append(f"<{tag}{attributes}>")
        if tag in {"p", "br", "li", "h2", "h3", "h4", "td", "th", "caption", "figcaption"}:
            self.text.append(" ")

    def handle_endtag(self, tag):
        if tag == "cite":
            self.citation = False
            return
        if tag in {"h2", "h3", "h4"}:
            self.heading = None
        if tag not in {"br", "hr", "img"}:
            self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        if self.citation:
            return
        self.parts.append(escape(data))
        self.text.append(data)
        if self.heading:
            self.heading["heading"] += data


def article_document(value):
    parser = ArticleParser()
    parser.feed(clean_article_html(value))
    return {
        "html": mark_safe("".join(parser.parts)),
        "headings": parser.headings,
        "references": parser.references,
        "text": "".join(parser.text),
    }


def text_content(value):
    return article_document(value)["text"]


def page_content_html(page):
    """Convert imported plain-text chapters without treating their text as HTML."""
    if page.content_html:
        return clean_article_html(page.content_html)
    parts = []
    for section in page.sections:
        if not isinstance(section, dict):
            continue
        heading = section.get("heading")
        body = section.get("body")
        if isinstance(heading, str) and heading:
            parts.append(f"<h2>{escape(heading)}</h2>")
        if isinstance(body, str) and body:
            parts.extend(
                "<p>" + escape(paragraph).replace("\n", "<br>") + "</p>"
                for paragraph in body.split("\n\n")
                if paragraph
            )
    return clean_article_html("".join(parts))
