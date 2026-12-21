"""Render the archived source text and cross-references for mathematics migrations."""

import re
from collections import defaultdict
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
from pathlib import Path

DATA = Path(__file__).parent / "data" / "basic_mathematics"
LINK = re.compile(r"\[([^\[\]\n]+)\]\(([a-z0-9-]+)\)")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MATH = re.compile(r"\\\(.*?\\\)|\\\[.*?\\\]", flags=re.S)
INLINE_TOKEN = re.compile(rf"{MATH.pattern}|{LINK.pattern}|`([^`\n]+)`", flags=re.S)
CODE_BLOCK = re.compile(r"```(?:lean|python|text|sql|sh)\n(.*?)\n```", flags=re.S)
EXCLUDED_TAGS = {"a", "cite", "code", "pre", "h2", "h3", "h4", "script", "style"}


@dataclass(frozen=True)
class Article:
    slug: str
    title: str
    summary: str
    paragraphs: list[str]
    references: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class SubjectArea:
    slug: str
    title: str
    difficulty: str
    articles: list[Article]


def read_subject_areas(data=DATA, *, references_file=None):
    if references_file is None:
        references_file = data / "references.tsv"
    references = {}
    for line in references_file.read_text(encoding="utf-8").splitlines():
        key, title, url = line.split("\t")
        references[key] = (title, url)

    areas = []
    slugs = set()
    for path in sorted(data.glob("[0-9][0-9]-*.txt")):
        header, *entries = re.split(r"\n## ", path.read_text(encoding="utf-8").strip())
        title, difficulty, reference_key = header.removeprefix("# ").strip().split("|")
        articles = []
        for entry in entries:
            heading, _, rest = entry.partition("\n")
            slug, article_title, *reference_override = heading.split("|")
            summary, *paragraphs = re.split(r"\n\s*\n", rest.strip())
            if not SLUG.fullmatch(slug) or slug in slugs:
                raise ValueError(f"Invalid or duplicate mathematics slug {slug!r} in {path.name}")
            if len(summary) > 240 or not summary or not paragraphs or len(article_title) > 140:
                raise ValueError(f"Invalid article metadata or missing prose for {slug}")
            keys = (reference_override[0] if reference_override else reference_key).split(",")
            sources = tuple(references[key] for key in keys)
            articles.append(Article(slug, article_title, summary, paragraphs, sources))
            slugs.add(slug)
        areas.append(SubjectArea(path.stem[3:], title, difficulty, articles))
    return areas


def article_link(label, slug, language):
    return f'<a href="/pages/{escape(slug, quote=True)}/" hreflang="{language}">{label}</a>'


def render_article(article, targets):
    def render_inline(match):
        label, target, code = match.groups()
        if code is not None:
            return f"<code>{escape(code)}</code>"
        if target is None:
            return escape(match[0])
        if target not in targets:
            raise ValueError(f"Unknown target {target!r} in {article.slug}")
        slug, language = targets[target]
        return article_link(escape(label), slug, language) if slug else escape(label)

    blocks = []
    for paragraph in article.paragraphs:
        if paragraph.startswith("### "):
            blocks.append(f"<h2>{escape(paragraph[4:])}</h2>")
            continue
        if code := CODE_BLOCK.fullmatch(paragraph):
            blocks.append(f"<pre><code>{escape(code[1])}</code></pre>")
            continue
        parts = []
        start = 0
        for match in INLINE_TOKEN.finditer(paragraph):
            parts.extend([escape(paragraph[start:match.start()]), render_inline(match)])
            start = match.end()
        parts.append(escape(paragraph[start:]))
        blocks.append(f"<p>{''.join(parts)}</p>")
    citations = "".join(
        f'<cite data-source-url="{escape(url)}" data-source-title="{escape(title)}"></cite>'
        for title, url in article.references
    )
    blocks[-1] = blocks[-1].removesuffix("</p>") + citations + "</p>"
    return "\n".join(blocks)


def advanced_links():
    editions = defaultdict(list)
    for line in (DATA / "advanced-links.tsv").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        number, language, target, phrase = line.split("\t")
        editions[int(number), language].append((target, phrase))
    return editions


class ProseLocations(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=False)
        self.locations = []
        self.line_offsets = [0, *(match.end() for match in re.finditer("\n", html))]
        self.excluded = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in EXCLUDED_TAGS:
            self.excluded.append(tag)

    def handle_endtag(self, tag):
        if self.excluded and self.excluded[-1] == tag:
            self.excluded.pop()

    def handle_data(self, data):
        if not self.excluded:
            line, column = self.getpos()
            self.locations.append((self.line_offsets[line - 1] + column, data))


def link_prose(html, links, targets):
    """Wrap one existing occurrence of each term without rewriting the article."""
    locations = ProseLocations(html).locations
    replacements = {}
    for target, phrase in links:
        slug, language = targets[target]
        if not slug or f'href="/pages/{slug}/"' in html:
            continue
        words = r"\s+".join(map(re.escape, phrase.split()))
        term = re.compile(rf"(?<!\w){words}(?!\w)", re.IGNORECASE)
        for offset, data in locations:
            prose = MATH.sub(lambda match: " " * len(match[0]), data)
            for match in term.finditer(prose):
                start, end = (offset + index for index in match.span())
                if any(start < right and end > left for left, right in replacements):
                    continue
                replacements[start, end] = article_link(html[start:end], slug, language)
                break
            else:
                continue
            break
    for (start, end), replacement in sorted(replacements.items(), reverse=True):
        html = html[:start] + replacement + html[end:]
    return html
