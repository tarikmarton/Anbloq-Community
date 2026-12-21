"""Relevance search across blogs, comments, people, topics, knowledge, and sources.

Search is strict on purpose. A result must contain every search word (or a
known synonym) as a whole word or as the start of a word, so "eu" never matches
"neutral" and "war" never matches "warning". Matching results are ranked by a
field-weighted term score (title > tags > forum > text > comments) that every
result explains. Results far below the best match are hidden behind a visible
"show weaker matches" link instead of padding the list.

Ranking is shared: explicit category filters and the NSFW opt-in determine
which documents a reader has chosen to see before that ranking is applied.
"""

import math
import re
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from difflib import get_close_matches

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db.models import Count, Max, Q
from django.utils import timezone
from django.utils.text import slugify
from django.utils import translation
from django.utils.translation import get_language, gettext as _, ngettext

from knowledge.models import Page
from sources.models import SourceLibraryEntry

from .models import Category, Comment, Post, PostImage, PostSource, Tag
from .models.taxonomy import ADULT_FORUM_SLUG
from accounts.category_preferences import hidden_post_q

MAX_TERMS = 8
CANDIDATE_LIMIT = 2000
SIDE_CANDIDATE_LIMIT = 400
RELATIVE_CUTOFF = 0.3
SNIPPET_LENGTH = 240
VOCABULARY_CACHE_SECONDS = 15 * 60

FIELD_WEIGHTS = {
    "title": 4.0,
    "tags": 3.0,
    "forum": 2.0,
    "author": 1.5,
    "sources": 1.0,
    "content": 1.0,
    "comments": 0.5,
}
BM25_K1 = 1.2
BM25_B = 0.75

STOPWORDS = frozenset(
    """
    a an and are as at be but by for from has have how i if in into is it its of on
    or that the their there this to was were what when where which who why will with
    about also can do does not no
    der die das den dem des ein eine einer eines einem einen und oder aber ist sind
    waren wie was wer wo warum wann mit von vom zu zum zur im am an auf aus bei
    fur uber unter nach vor nicht kein keine es sie er wir ihr ich du sich auch noch
    nur so dass als wenn
    """.split()
)

# Short acronyms that collide with everyday words are matched case-sensitively.
CASED_ACRONYMS = {"US": ("usa", "united states"), "IT": (), "WHO": (), "UN": ("united nations",)}

SYNONYM_GROUPS = (
    ("eu", "european union", "europaische union"),
    ("usa", "united states", "vereinigte staaten", "amerika"),
    ("uk", "united kingdom", "great britain", "britain", "grossbritannien"),
    ("ai", "ki", "artificial intelligence", "kunstliche intelligenz"),
    ("united nations", "vereinte nationen"),
    ("russia", "russland"),
    ("germany", "deutschland"),
    ("france", "frankreich"),
    ("turkey", "turkei"),
    ("india", "indien"),
    ("election", "wahl"),
    ("war", "krieg"),
    ("law", "gesetz"),
    ("regulation", "regulierung"),
    ("migration", "immigration", "einwanderung"),
    ("democracy", "demokratie"),
    ("government", "regierung"),
    ("party", "partei"),
    ("game", "spiel"),
    ("movie", "film"),
    ("television", "tv", "fernsehen"),
    ("series", "serie"),
    ("music", "musik"),
    ("security", "sicherheit"),
    ("cybersecurity", "it security", "infosec"),
    ("anti cheat", "anticheat"),
    ("esports", "e sports"),
    ("vr", "virtual reality"),
)

STEM_SUFFIXES = ("ungen", "ung", "ies", "ing", "ern", "en", "er", "es", "ed", "s", "e", "n")

TOKEN_RE = re.compile(
    r'(?P<neg>-)?(?:(?P<key>[^\W\d_]+):)?(?:"(?P<quoted>[^"]*)"?|(?P<bare>\S+))'
)
WORD_SPLIT_RE = re.compile(r"[\W_]+")
MARKUP_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)\s]+\)")
MARKUP_LINE_RE = re.compile(r"^\s{0,3}(?:#{1,6}\s+|>\s?|[-*+]\s+)", re.MULTILINE)
MARKUP_INLINE_RE = re.compile(r"\*\*|__|~~|`")
WHITESPACE_RE = re.compile(r"\s+")

OPERATOR_ALIASES = {
    "in": "forum",
    "forum": "forum",
    "type": "type",
    "typ": "type",
    "by": "author",
    "from": "author",
    "von": "author",
    "author": "author",
    "autor": "author",
    "tag": "tag",
    "before": "before",
    "vor": "before",
    "bis": "before",
    "after": "after",
    "nach": "after",
    "seit": "after",
    "year": "year",
    "jahr": "year",
    "is": "is",
    "ist": "is",
    "has": "has",
    "hat": "has",
}
FLAG_ALIASES = {
    "locked": "locked",
    "gesperrt": "locked",
    "open": "open",
    "offen": "open",
    "edited": "edited",
    "bearbeitet": "edited",
    "sources": "sources",
    "source": "sources",
    "quellen": "sources",
    "quelle": "sources",
    "images": "images",
    "image": "images",
    "bilder": "images",
    "bild": "images",
}
FLAG_OPERATOR = {
    "locked": "is",
    "open": "is",
    "edited": "is",
    "sources": "has",
    "images": "has",
}


class _FoldTable(dict):
    """str.translate table that strips accents while keeping one char per char."""

    def __missing__(self, code):
        char = chr(code)
        base = "".join(
            part
            for part in unicodedata.normalize("NFKD", char)
            if not unicodedata.combining(part)
        )
        result = base if len(base) == 1 else char
        self[code] = result
        return result


_FOLD_TABLE = _FoldTable()


def fold(text):
    """Lowercase and strip accents without changing the string length.

    Keeping offsets stable lets highlights found in the folded text be applied
    to the original text.
    """
    lowered = text.lower()
    if len(lowered) != len(text):
        lowered = "".join(
            char.lower() if len(char.lower()) == 1 else char for char in text
        )
    if lowered.isascii():
        return lowered
    return lowered.translate(_FOLD_TABLE)


def stem(word):
    if len(word) < 5 or not word.isalpha():
        return word
    for suffix in STEM_SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def normalize_words(text):
    return [part for part in WORD_SPLIT_RE.split(fold(text)) if part]


def _build_synonyms():
    synonyms = {}
    for group in SYNONYM_GROUPS:
        members = tuple(" ".join(normalize_words(member)) for member in group)
        for member in members:
            for key in {member, stem(member)}:
                synonyms.setdefault(key, set()).update(members)
    return synonyms


SYNONYMS = _build_synonyms()


def clean_markup(text):
    text = MARKUP_LINK_RE.sub(r"\1", text)
    text = MARKUP_LINE_RE.sub("", text)
    text = MARKUP_INLINE_RE.sub("", text)
    return WHITESPACE_RE.sub(" ", text).strip()


@dataclass
class Matcher:
    regex: re.Pattern
    weight: float = 1.0
    case_sensitive: bool = False


@dataclass
class Term:
    label: str
    raw: str
    matchers: list
    db_values: list
    words: list
    is_phrase: bool = False
    can_correct: bool = False

    def hits(self, text):
        original, folded = text
        if not original:
            return 0.0
        total = 0.0
        for matcher in self.matchers:
            source = original if matcher.case_sensitive else folded
            total += matcher.weight * sum(1 for _ in matcher.regex.finditer(source))
        return total

    def spans(self, text):
        original, folded = text
        for matcher in self.matchers:
            source = original if matcher.case_sensitive else folded
            for match in matcher.regex.finditer(source):
                yield match.start(), match.end()


def _variant_matchers(variant):
    parts = normalize_words(variant)
    if not parts:
        return [], None
    if len(parts) > 1:
        last = parts[-1]
        tail = stem(last)
        body = r"[\W_]*".join(re.escape(part) for part in parts[:-1] + [tail])
        ending = r"\w*" if tail != last or len(last) > 3 else r"(?!\w)"
        regex = re.compile(r"(?<!\w)" + body + ending)
        return [Matcher(regex)], max(parts, key=len)

    part = parts[0]
    if len(part) <= 3 or part.isdigit():
        return [Matcher(re.compile(r"(?<!\w)" + re.escape(part) + r"(?!\w)"))], part
    root = stem(part)
    matchers = [Matcher(re.compile(r"(?<!\w)" + re.escape(root) + r"\w*"))]
    if len(root) >= 5:
        # Inside compounds ("Ukrainekrieg", "anticheat") a match counts half.
        matchers.append(Matcher(re.compile(r"(?<=\w)" + re.escape(root)), weight=0.5))
    return matchers, root


def word_term(raw):
    folded = " ".join(normalize_words(raw))
    if not folded:
        return None

    if raw in CASED_ACRONYMS:
        matchers = [
            Matcher(
                re.compile(r"(?<!\w)" + re.escape(raw) + r"(?!\w)"), case_sensitive=True
            )
        ]
        db_values = [raw]
        for alias in CASED_ACRONYMS[raw]:
            alias_matchers, db_value = _variant_matchers(alias)
            matchers.extend(alias_matchers)
            db_values.append(db_value)
        return Term(raw, raw, matchers, db_values, [folded])

    variants = {folded}
    variants.update(SYNONYMS.get(folded, ()))
    variants.update(SYNONYMS.get(stem(folded), ()))
    matchers = []
    db_values = []
    patterns = set()
    for variant in sorted(variants):
        variant_matchers, db_value = _variant_matchers(variant)
        for matcher in variant_matchers:
            if matcher.regex.pattern not in patterns:
                patterns.add(matcher.regex.pattern)
                matchers.append(matcher)
        if db_value and db_value not in db_values:
            db_values.append(db_value)
    lowered = raw.lower().strip(".,;:!?()[]{}'\"")
    if lowered and lowered != folded and lowered not in db_values:
        db_values.append(lowered)
    if not matchers:
        return None
    return Term(
        raw,
        raw,
        matchers,
        db_values,
        folded.split(),
        can_correct=len(variants) == 1 and " " not in folded and len(folded) >= 3,
    )


def phrase_term(raw_phrase, raw):
    parts = normalize_words(raw_phrase)
    if not parts:
        return None
    if len(parts) == 1:
        term = word_term(raw_phrase)
        if term:
            term.raw = raw
        return term
    body = r"[\W_]+".join(re.escape(part) for part in parts)
    regex = re.compile(r"(?<!\w)" + body + r"(?!\w)")
    db_value = WHITESPACE_RE.sub(" ", raw_phrase.strip().lower())
    return Term(
        f"“{raw_phrase.strip()}”",
        raw,
        [Matcher(regex)],
        [db_value],
        parts,
        is_phrase=True,
    )


def _parse_date(value):
    match = re.fullmatch(r"(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", value.strip())
    if not match:
        return None
    year, month, day = match.groups()
    try:
        start = date(int(year), int(month or 1), int(day or 1))
    except ValueError:
        return None
    if day:
        end = start + timedelta(days=1)
    elif month:
        end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    else:
        end = date(start.year + 1, 1, 1)
    return start, end


@dataclass
class Chip:
    label: str
    raw: str


@dataclass
class ParsedQuery:
    raw: str
    terms: list = field(default_factory=list)
    excluded: list = field(default_factory=list)
    tags: list = field(default_factory=list)
    authors: list = field(default_factory=list)
    forums: list = field(default_factory=list)
    types: list = field(default_factory=list)
    after: date = None
    before: date = None
    flags: set = field(default_factory=set)
    ignored: list = field(default_factory=list)
    unknown: list = field(default_factory=list)
    chips: list = field(default_factory=list)

    @property
    def words(self):
        return [word for term in self.terms for word in term.words]

    @property
    def has_filters(self):
        return bool(
            self.tags
            or self.authors
            or self.forums
            or self.types
            or self.after
            or self.before
            or self.flags
        )

    @property
    def is_empty(self):
        return not self.terms and not self.has_filters

    def without(self, raw):
        """The raw query with one token removed, for "remove filter" links."""
        pattern = r"(?<!\S)" + re.escape(raw) + r"(?!\S)"
        return WHITESPACE_RE.sub(" ", re.sub(pattern, " ", self.raw, count=1)).strip()


def parse_query(raw):
    raw = WHITESPACE_RE.sub(" ", (raw or "").strip())
    parsed = ParsedQuery(raw=raw)
    post_types = {}
    for language, _name in settings.LANGUAGES:
        with translation.override(language):
            for value, label in Post.PostType.choices:
                if value != Post.PostType.TRACE:
                    post_types[fold(value)] = value
                    post_types[fold(str(label)).replace(" ", "_")] = value
                    post_types[fold(str(label)).replace(" ", "")] = value

    for match in TOKEN_RE.finditer(raw):
        token = match.group(0)
        negated = bool(match.group("neg"))
        key = OPERATOR_ALIASES.get(fold(match.group("key") or ""))
        quoted = match.group("quoted")
        value = quoted if quoted is not None else (match.group("bare") or "")

        if match.group("key") and not key:
            # "https://…" or "note:" – not an operator, search it as text.
            key, quoted, value = None, None, token.lstrip("-")

        if key and value:
            value = value.strip()
            if key == "tag":
                parsed.tags.append(value.lstrip("#"))
                parsed.chips.append(Chip(f"#{value.lstrip('#')}", token))
            elif key == "author":
                parsed.authors.append(value.lstrip("@"))
                parsed.chips.append(Chip(f"@{value.lstrip('@')}", token))
            elif key == "forum":
                parsed.forums.append(value)
                parsed.chips.append(Chip(_("Forum: %(name)s") % {"name": value}, token))
            elif key == "type":
                post_type = post_types.get(fold(value).replace("-", "_"))
                if post_type:
                    parsed.types.append(post_type)
                    parsed.chips.append(
                        Chip(
                            _("Type: %(type)s")
                            % {"type": Post.PostType(post_type).label},
                            token,
                        )
                    )
                else:
                    parsed.unknown.append(token)
            elif key in {"before", "after", "year"}:
                span = _parse_date(value)
                if not span:
                    parsed.unknown.append(token)
                    continue
                start, end = span
                if key == "before":
                    parsed.before = start
                    parsed.chips.append(Chip(_("Before %(date)s") % {"date": value}, token))
                elif key == "after":
                    parsed.after = start
                    parsed.chips.append(Chip(_("From %(date)s") % {"date": value}, token))
                else:
                    parsed.after, parsed.before = start, end
                    parsed.chips.append(Chip(_("Year %(year)s") % {"year": value}, token))
            elif key in {"is", "has"}:
                flag = FLAG_ALIASES.get(fold(value))
                if flag and FLAG_OPERATOR[flag] == key:
                    parsed.flags.add(flag)
                    parsed.chips.append(Chip(f"{key}:{flag}", token))
                else:
                    parsed.unknown.append(token)
            continue

        if quoted is None and value.startswith("#") and len(value) > 1 and not negated:
            parsed.tags.append(value[1:])
            parsed.chips.append(Chip(value, token))
            continue
        if quoted is None and value.startswith("@") and len(value) > 1 and not negated:
            parsed.authors.append(value[1:])
            parsed.chips.append(Chip(value, token))
            continue

        if quoted is not None:
            term = phrase_term(quoted, token)
        else:
            stripped = value.strip(".,;:!?()[]{}'\"“”„")
            if not stripped:
                continue
            if (
                not negated
                and fold(stripped) in STOPWORDS
                and stripped not in CASED_ACRONYMS
            ):
                parsed.ignored.append(stripped)
                continue
            term = word_term(stripped)
            if term:
                term.raw = token
        if not term:
            continue
        if negated:
            parsed.excluded.append(term)
            parsed.chips.append(Chip(_("without %(term)s") % {"term": term.label}, token))
        elif len(parsed.terms) < MAX_TERMS:
            parsed.terms.append(term)
        else:
            parsed.ignored.append(term.label)
    return parsed


def prepared(text):
    text = text or ""
    return text, fold(text)


def saturate(tf, norm=1.0):
    return tf * (BM25_K1 + 1) / (tf + BM25_K1 * norm)


def idf(document_count, total):
    return math.log(1 + (total - document_count + 0.5) / (document_count + 0.5))


def phrase_regex(words):
    if len(words) < 2:
        return None
    return re.compile(r"(?<!\w)" + r"[\W_]+".join(re.escape(w) for w in words))


def smallest_window(text, terms):
    """Length in characters of the shortest stretch containing every term."""
    positions = sorted(
        (start, index)
        for index, term in enumerate(terms)
        for start, _end in term.spans(text)
    )
    if not positions:
        return None
    needed = len(terms)
    counts = {}
    best = None
    left = 0
    for right, (position, index) in enumerate(positions):
        counts[index] = counts.get(index, 0) + 1
        while len(counts) == needed:
            window = position - positions[left][0]
            best = window if best is None else min(best, window)
            left_index = positions[left][1]
            counts[left_index] -= 1
            if not counts[left_index]:
                del counts[left_index]
            left += 1
    return best


def merge_spans(spans):
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def highlight(text, spans, offset=0, length=None):
    """Split text into (segment, is_match) pairs; templates escape each segment."""
    end_limit = len(text) if length is None else offset + length
    segments = []
    cursor = offset
    for start, end in merge_spans(spans):
        if end <= offset or start >= end_limit:
            continue
        start, end = max(start, offset), min(end, end_limit)
        if start > cursor:
            segments.append((text[cursor:start], False))
        segments.append((text[start:end], True))
        cursor = end
    if cursor < end_limit:
        segments.append((text[cursor:end_limit], False))
    return segments


def snippet(text, terms, length=SNIPPET_LENGTH):
    """The window of text that covers the most distinct terms, highlighted."""
    original = text[0]
    spans_by_term = [list(term.spans(text)) for term in terms]
    all_spans = [span for spans in spans_by_term for span in spans]
    if not original:
        return []
    if not all_spans or len(original) <= length:
        cut = original[:length]
        if len(original) > length:
            cut = cut.rsplit(" ", 1)[0]
        segments = highlight(cut, [s for s in all_spans if s[1] <= len(cut)])
        if len(original) > len(cut):
            segments.append(("…", False))
        return segments

    best_start, best_key = 0, (-1, -1)
    for candidate, _end in all_spans:
        start = max(0, candidate - 60)
        stop = start + length
        covered = sum(
            1 for spans in spans_by_term if any(start <= s and e <= stop for s, e in spans)
        )
        hits = sum(1 for s, e in all_spans if start <= s and e <= stop)
        key = (covered, hits)
        if key > best_key:
            best_start, best_key = start, key

    start = best_start
    if start > 0:
        space = original.find(" ", start)
        start = space + 1 if 0 <= space < start + 30 else start
    stop = min(len(original), start + length)
    if stop < len(original):
        space = original.rfind(" ", start, stop)
        stop = space if space > start + length // 2 else stop
    segments = highlight(original, all_spans, offset=start, length=stop - start)
    if start > 0:
        segments.insert(0, ("…", False))
    if stop < len(original):
        segments.append(("…", False))
    return segments


def _category_names(category):
    names = {category.name, str(category.localized_name)}
    return " · ".join(sorted(names))


def _matching_category_ids(term, categories):
    return [
        category.pk
        for category in categories
        if term.hits(prepared(_category_names(category)))
    ]


def _post_term_q(term, categories):
    q = Q()
    for value in term.db_values:
        q |= (
            Q(title__icontains=value)
            | Q(content__icontains=value)
            | Q(author__username__icontains=value)
            | Q(author__profile__display_name__icontains=value)
            | Q(
                pk__in=Post.tags.through.objects.filter(
                    tag__name__icontains=value
                ).values("post_id")
            )
            | Q(
                pk__in=Comment.objects.filter(
                    deleted=False, content__icontains=value
                ).values("post_id")
            )
            | Q(pk__in=PostSource.objects.filter(title__icontains=value).values("post_id"))
        )
    category_ids = _matching_category_ids(term, categories)
    if category_ids:
        q |= Q(category_id__in=category_ids) | Q(subcategory_id__in=category_ids)
    return q


def resolve_forums(values, categories):
    """Categories named by in:/forum: values, including their subforums."""
    matched = set()
    for value in values:
        wanted_slug = slugify(value)
        wanted = fold(value).strip()
        for category in categories:
            names = {fold(category.name), fold(str(category.localized_name))}
            if category.slug == wanted_slug or wanted in names:
                matched.add(category.pk)
    for category in categories:
        if category.parent_id in matched:
            matched.add(category.pk)
    return matched


@dataclass
class PostFilters:
    """Filters from the form fields, applied on top of the query operators."""

    forum: Category = None
    post_type: str = ""
    period: str = ""
    hidden_category_slugs: tuple[str, ...] = ()


def _period_bounds(period):
    now = timezone.now()
    if period == "week":
        return now - timedelta(days=7), None
    if period == "month":
        return now - timedelta(days=31), None
    if period == "year":
        return now - timedelta(days=365), None
    if period == "older":
        return None, now - timedelta(days=365)
    return None, None


def _aware(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def filter_posts(queryset, parsed, filters, categories):
    """Apply query operators and form filters to a Post queryset."""
    queryset = queryset.exclude(hidden_post_q(filters.hidden_category_slugs))
    for tag in parsed.tags:
        tag_posts = Post.tags.through.objects.filter(
            Q(tag__name__iexact=tag) | Q(tag__slug=slugify(tag))
        ).values("post_id")
        queryset = queryset.filter(pk__in=tag_posts)
    for author in parsed.authors:
        queryset = queryset.filter(author__username__iexact=author)
    if parsed.forums:
        forum_ids = resolve_forums(parsed.forums, categories)
        queryset = queryset.filter(
            Q(category_id__in=forum_ids) | Q(subcategory_id__in=forum_ids)
        )
    if filters.forum:
        ids = [filters.forum.pk] + [
            category.pk for category in categories if category.parent_id == filters.forum.pk
        ]
        queryset = queryset.filter(Q(category_id__in=ids) | Q(subcategory_id__in=ids))
    types = list(parsed.types)
    if filters.post_type:
        types.append(filters.post_type)
    for post_type in types:
        queryset = queryset.filter(post_type=post_type)
    if parsed.after:
        queryset = queryset.filter(created_at__gte=_aware(parsed.after))
    if parsed.before:
        queryset = queryset.filter(created_at__lt=_aware(parsed.before))
    since, until = _period_bounds(filters.period)
    if since:
        queryset = queryset.filter(created_at__gte=since)
    if until:
        queryset = queryset.filter(created_at__lt=until)
    if "locked" in parsed.flags:
        queryset = queryset.filter(locked=True)
    if "open" in parsed.flags:
        queryset = queryset.filter(locked=False)
    if "edited" in parsed.flags:
        queryset = queryset.filter(edited=True)
    if "sources" in parsed.flags:
        queryset = queryset.filter(pk__in=PostSource.objects.values("post_id"))
    if "images" in parsed.flags:
        queryset = queryset.filter(pk__in=PostImage.objects.values("post_id"))
    return queryset


@dataclass
class Hit:
    pk: int
    score: float
    created_at: datetime
    activity_at: datetime = None
    comment_count: int = 0
    reasons: list = field(default_factory=list)
    title: list = field(default_factory=list)
    snippet: list = field(default_factory=list)
    snippet_from_comment: bool = False
    relevance: int = 100


@dataclass
class RankedResults:
    hits: list = field(default_factory=list)
    hidden: int = 0
    truncated: bool = False
    term_counts: list = field(default_factory=list)

    @property
    def count(self):
        return len(self.hits)


def apply_cutoff(hits, show_all, use_cutoff=True):
    hits.sort(key=lambda hit: (-hit.score, -hit.created_at.timestamp()))
    if not hits:
        return hits, 0
    top = hits[0].score or 1.0
    for hit in hits:
        hit.relevance = max(1, round(100 * hit.score / top))
    if show_all or not use_cutoff:
        return hits, 0
    kept = [hit for hit in hits if hit.score >= RELATIVE_CUTOFF * top]
    return kept, len(hits) - len(kept)


def sort_hits(hits, sort):
    if sort == "newest":
        hits.sort(key=lambda hit: hit.created_at, reverse=True)
    elif sort == "oldest":
        hits.sort(key=lambda hit: hit.created_at)
    elif sort == "active":
        hits.sort(key=lambda hit: hit.activity_at or hit.created_at, reverse=True)
    elif sort == "discussed":
        hits.sort(key=lambda hit: (hit.comment_count, hit.score), reverse=True)
    return hits


def visible_posts(include_nsfw):
    if not include_nsfw:
        return Post.objects.public_blogs()
    return Post.objects.filter(deleted=False).exclude(post_type=Post.PostType.TRACE)


def search_posts(parsed, filters, *, include_nsfw, sort="relevance", show_all=False):
    categories = list(Category.objects.all())
    base = filter_posts(visible_posts(include_nsfw), parsed, filters, categories)
    results = RankedResults()
    if not parsed.terms and not parsed.has_filters and not filters.forum:
        return results

    term_qs = [_post_term_q(term, categories) for term in parsed.terms]
    if parsed.terms:
        total = base.count()
        for term, term_q in zip(parsed.terms, term_qs):
            count = base.filter(term_q).count()
            results.term_counts.append((term, count))
    candidates = base
    for term_q in term_qs:
        candidates = candidates.filter(term_q)

    rows = list(
        candidates.order_by("-created_at").values(
            "pk",
            "title",
            "content",
            "created_at",
            "category_id",
            "subcategory_id",
            "author__username",
            "author__profile__display_name",
        )[:CANDIDATE_LIMIT]
    )
    results.truncated = len(rows) == CANDIDATE_LIMIT
    if not rows:
        return results

    candidate_ids = candidates.order_by("-created_at").values("pk")[:CANDIDATE_LIMIT]
    tags = {}
    for post_id, name in Post.tags.through.objects.filter(
        post_id__in=candidate_ids
    ).values_list("post_id", "tag__name"):
        tags.setdefault(post_id, []).append(name)
    source_titles = {}
    for post_id, title in PostSource.objects.filter(
        post_id__in=candidate_ids
    ).exclude(title="").values_list("post_id", "title"):
        source_titles.setdefault(post_id, []).append(title)
    comment_stats = {
        row["post_id"]: row
        for row in Comment.objects.filter(post_id__in=candidate_ids, deleted=False)
        .values("post_id")
        .annotate(total=Count("pk"), latest=Max("created_at"))
    }
    upvotes = dict(
        Post.upvotes.through.objects.filter(post_id__in=candidate_ids)
        .values("post_id")
        .annotate(total=Count("pk"))
        .values_list("post_id", "total")
    )
    downvotes = dict(
        Post.downvotes.through.objects.filter(post_id__in=candidate_ids)
        .values("post_id")
        .annotate(total=Count("pk"))
        .values_list("post_id", "total")
    )
    matching_comments = {}
    if parsed.terms:
        any_term = Q()
        for term in parsed.terms:
            for value in term.db_values:
                any_term |= Q(content__icontains=value)
        for post_id, content in (
            Comment.objects.filter(post_id__in=candidate_ids, deleted=False)
            .filter(any_term)
            .values_list("post_id", "content")[: CANDIDATE_LIMIT * 3]
        ):
            matching_comments.setdefault(post_id, []).append(content)

    category_by_id = {category.pk: category for category in categories}
    term_idf = [
        idf(count, total) for _term, count in results.term_counts
    ] or [1.0]
    mean_idf = sum(term_idf) / len(term_idf)
    average_length = sum(len(row["content"]) for row in rows) / len(rows) or 1
    query_phrase = phrase_regex(parsed.words)
    query_folded = " ".join(parsed.words)

    hits = []
    for row in rows:
        pk = row["pk"]
        content = prepared(clean_markup(row["content"]))
        forum_names = [
            _category_names(category_by_id[category_id])
            for category_id in (row["category_id"], row["subcategory_id"])
            if category_id in category_by_id
        ]
        fields = {
            "title": prepared(row["title"]),
            "tags": prepared(" · ".join(tags.get(pk, []))),
            "forum": prepared(" · ".join(forum_names)),
            "author": prepared(
                f"{row['author__username']} {row['author__profile__display_name'] or ''}"
            ),
            "sources": prepared(" · ".join(source_titles.get(pk, []))),
            "content": content,
            "comments": prepared("\n".join(matching_comments.get(pk, []))),
        }
        if any(
            term.hits(fields[name])
            for term in parsed.excluded
            for name in ("title", "content", "tags")
        ):
            continue

        stats = comment_stats.get(pk, {})
        comment_count = stats.get("total", 0)
        hit = Hit(
            pk=pk,
            score=1.0,
            created_at=row["created_at"],
            activity_at=stats.get("latest") or row["created_at"],
            comment_count=comment_count,
        )
        if parsed.terms:
            if not _score_post(
                hit, parsed, fields, term_idf, mean_idf, average_length, query_phrase, query_folded
            ):
                continue
            net_votes = upvotes.get(pk, 0) - downvotes.get(pk, 0)
            hit.score += 0.3 * math.log1p(comment_count) + 0.2 * math.log1p(max(net_votes, 0))
        else:
            hit.title = [(row["title"], False)]
            hit.snippet = snippet(content, [])
        hits.append(hit)

    hits, results.hidden = apply_cutoff(hits, show_all, use_cutoff=bool(parsed.terms))
    if not parsed.terms and sort == "relevance":
        sort = "newest"
    results.hits = sort_hits(hits, sort)
    return results


def _score_post(hit, parsed, fields, term_idf, mean_idf, average_length, query_phrase, query_folded):
    content_norm = 1 - BM25_B + BM25_B * len(fields["content"][0]) / average_length
    score = 0.0
    matched_in = {name: [] for name in FIELD_WEIGHTS}
    for term, weight in zip(parsed.terms, term_idf):
        term_score = 0.0
        for name, field_weight in FIELD_WEIGHTS.items():
            tf = term.hits(fields[name])
            if not tf:
                continue
            matched_in[name].append(term)
            norm = content_norm if name == "content" else 1.0
            term_score += field_weight * saturate(tf, norm)
        if not term_score:
            return False
        score += weight * term_score

    title_folded = " ".join(normalize_words(fields["title"][0]))
    reasons = []
    if title_folded == query_folded:
        score += 3 * mean_idf
        reasons.append(_("exact title"))
    elif query_phrase and query_phrase.search(fields["title"][1]):
        score += 2 * mean_idf
        reasons.append(_("exact phrase in title"))
    elif query_phrase and query_phrase.search(fields["content"][1]):
        score += mean_idf
        reasons.append(_("exact phrase in text"))
    elif len(parsed.terms) > 1:
        window = smallest_window(fields["content"], parsed.terms)
        if window is not None and window <= 80:
            score += mean_idf
            reasons.append(_("words close together"))
        elif window is not None and window <= 250:
            score += 0.5 * mean_idf
    if len(matched_in["title"]) == len(parsed.terms) and title_folded != query_folded:
        score += 1.5 * mean_idf

    tag_names = [part.strip() for part in fields["tags"][0].split("·") if part.strip()]
    exact_tags = [
        name for name in tag_names
        if " ".join(normalize_words(name)) in {query_folded, *parsed.words}
    ]
    if exact_tags:
        score += 1.5 * mean_idf

    if matched_in["title"]:
        reasons.insert(0, _("title: %(terms)s") % {"terms": _labels(matched_in["title"])})
    if matched_in["tags"]:
        matched_tags = [
            name for name in tag_names
            if any(term.hits(prepared(name)) for term in matched_in["tags"])
        ]
        reasons.append(_("tag: %(tags)s") % {"tags": ", ".join(f"#{n}" for n in matched_tags)})
    if matched_in["forum"]:
        reasons.append(_("forum: %(terms)s") % {"terms": _labels(matched_in["forum"])})
    if matched_in["author"]:
        reasons.append(_("author: %(terms)s") % {"terms": _labels(matched_in["author"])})
    if matched_in["sources"]:
        reasons.append(_("source title: %(terms)s") % {"terms": _labels(matched_in["sources"])})
    text_hits = sum(1 for term in parsed.terms for _span in term.spans(fields["content"]))
    if text_hits:
        reasons.append(
            ngettext("%(count)s match in the text", "%(count)s matches in the text", text_hits)
            % {"count": text_hits}
        )
    if matched_in["comments"]:
        comment_count = sum(
            1
            for comment in fields["comments"][0].split("\n")
            if comment and any(term.hits(prepared(comment)) for term in parsed.terms)
        )
        reasons.append(
            ngettext("%(count)s matching comment", "%(count)s matching comments", comment_count)
            % {"count": comment_count}
        )

    hit.score = score
    hit.reasons = reasons
    hit.title = highlight(
        fields["title"][0],
        [span for term in parsed.terms for span in term.spans(fields["title"])],
    )
    if any(term.hits(fields["content"]) for term in parsed.terms):
        hit.snippet = snippet(fields["content"], parsed.terms)
    elif matched_in["comments"]:
        best = max(
            fields["comments"][0].split("\n"),
            key=lambda comment: sum(term.hits(prepared(comment)) for term in parsed.terms),
        )
        hit.snippet = snippet(prepared(clean_markup(best)), parsed.terms)
        hit.snippet_from_comment = True
    else:
        hit.snippet = snippet(fields["content"], [])
    return True


def _labels(terms):
    return ", ".join(term.label for term in terms)


def search_comments(parsed, filters, *, include_nsfw, sort="relevance", show_all=False):
    results = RankedResults()
    if not parsed.terms:
        return results
    categories = list(Category.objects.all())
    # Dates and @author describe the comment itself; the rest describes its blog.
    post_level = replace(parsed, authors=[], after=None, before=None)
    posts = filter_posts(
        visible_posts(include_nsfw),
        post_level,
        PostFilters(forum=filters.forum, post_type=filters.post_type,
                    hidden_category_slugs=filters.hidden_category_slugs),
        categories,
    )
    queryset = Comment.objects.filter(deleted=False, post__in=posts.values("pk"))
    for author in parsed.authors:
        queryset = queryset.filter(author__username__iexact=author)
    if parsed.after:
        queryset = queryset.filter(created_at__gte=_aware(parsed.after))
    if parsed.before:
        queryset = queryset.filter(created_at__lt=_aware(parsed.before))
    since, until = _period_bounds(filters.period)
    if since:
        queryset = queryset.filter(created_at__gte=since)
    if until:
        queryset = queryset.filter(created_at__lt=until)

    total = queryset.count()
    term_idf = []
    for term in parsed.terms:
        term_q = Q()
        for value in term.db_values:
            term_q |= Q(content__icontains=value)
        term_idf.append(idf(queryset.filter(term_q).count(), total))
        queryset = queryset.filter(term_q)

    rows = list(
        queryset.order_by("-created_at").values(
            "pk", "content", "created_at", "post__title"
        )[:CANDIDATE_LIMIT]
    )
    results.truncated = len(rows) == CANDIDATE_LIMIT
    upvotes = dict(
        Comment.upvotes.through.objects.filter(
            comment_id__in=queryset.order_by("-created_at").values("pk")[:CANDIDATE_LIMIT]
        )
        .values("comment_id")
        .annotate(total=Count("pk"))
        .values_list("comment_id", "total")
    )
    query_phrase = phrase_regex(parsed.words)
    hits = []
    for row in rows:
        text = prepared(clean_markup(row["content"]))
        thread_title = prepared(row["post__title"])
        if any(
            term.hits(text) or term.hits(thread_title) for term in parsed.excluded
        ):
            continue
        score = 0.0
        for term, weight in zip(parsed.terms, term_idf):
            tf = term.hits(text)
            if not tf:
                score = None
                break
            score += weight * saturate(tf)
        if score is None:
            continue
        reasons = []
        if query_phrase and query_phrase.search(text[1]):
            score *= 1.5
            reasons.append(_("exact phrase"))
        elif len(parsed.terms) > 1:
            window = smallest_window(text, parsed.terms)
            if window is not None and window <= 80:
                score *= 1.25
                reasons.append(_("words close together"))
        score += 0.2 * math.log1p(upvotes.get(row["pk"], 0))
        hits.append(
            Hit(
                pk=row["pk"],
                score=score,
                created_at=row["created_at"],
                reasons=reasons,
                snippet=snippet(text, parsed.terms),
            )
        )
    hits, results.hidden = apply_cutoff(hits, show_all)
    if sort in {"active", "discussed"}:
        sort = "relevance"
    results.hits = sort_hits(hits, sort)
    return results


def _name_score(parsed, values, *, exact_bonus=100.0, field_weight=10.0):
    """Score short names (tags, forums, usernames) against the query words.

    A name qualifies when it equals the query, or when one of its words starts
    with at least one query term. Matching more of the query scores higher.
    """
    text = prepared(" · ".join(value for value in values if value))
    if not text[0]:
        return 0.0, []
    query = " ".join(parsed.words)
    names = {" ".join(normalize_words(value)) for value in values if value}
    if query and query in names:
        return exact_bonus, list(parsed.terms)
    matched = [term for term in parsed.terms if term.hits(text)]
    if not matched:
        return 0.0, []
    return field_weight * len(matched) / len(parsed.terms), matched


def search_people(parsed):
    if not parsed.terms and not parsed.authors:
        return []
    queryset = User.objects.filter(is_active=True).select_related(
        "profile__badge_preference", "billing_customer__subscription"
    )
    if parsed.terms:
        for term in parsed.terms:
            term_q = Q()
            for value in term.db_values:
                term_q |= (
                    Q(username__icontains=value)
                    | Q(profile__display_name__icontains=value)
                    | Q(profile__bio__icontains=value)
                )
            queryset = queryset.filter(term_q)
    else:
        author_q = Q()
        for author in parsed.authors:
            author_q |= Q(username__iexact=author)
        queryset = queryset.filter(author_q)

    people = []
    for person in queryset.order_by("date_joined")[:SIDE_CANDIDATE_LIMIT]:
        profile = getattr(person, "profile", None)
        display_name = profile.display_name if profile else ""
        if not parsed.terms:
            person.search_score = 100.0
            person.search_reasons = [_("username")]
            people.append(person)
            continue
        name_score, name_terms = _name_score(parsed, [person.username, display_name])
        bio = prepared(profile.bio if profile else "")
        bio_terms = [term for term in parsed.terms if term.hits(bio)]
        if len({id(t) for t in name_terms + bio_terms}) < len(parsed.terms):
            continue
        reasons = []
        if fold(person.username) == " ".join(parsed.words).replace(" ", ""):
            name_score = 120.0
            reasons.append(_("exact username"))
        elif name_terms:
            reasons.append(_("name: %(terms)s") % {"terms": _labels(name_terms)})
        if bio_terms:
            reasons.append(_("bio: %(terms)s") % {"terms": _labels(bio_terms)})
        person.search_score = name_score + 3.0 * len(bio_terms) / len(parsed.terms)
        person.search_reasons = reasons
        people.append(person)
    people.sort(key=lambda person: (-person.search_score, person.date_joined))
    return _cut(people)


def _cut(items):
    if not items:
        return items
    top = items[0].search_score or 1.0
    return [item for item in items if item.search_score >= RELATIVE_CUTOFF * top]


def search_tags(parsed, *, include_nsfw, hidden_category_slugs=()):
    if not parsed.terms and not parsed.tags:
        return []
    post_filter = Q(posts__deleted=False) & ~Q(posts__post_type=Post.PostType.TRACE)
    post_filter &= Q(posts__in=visible_posts(include_nsfw).exclude(
        hidden_post_q(hidden_category_slugs)
    ).values("pk"))
    if not include_nsfw:
        post_filter &= Q(posts__is_nsfw=False)
    lookup = Q()
    for term in parsed.terms:
        for value in term.db_values:
            lookup |= Q(name__icontains=value)
    for tag in parsed.tags:
        lookup |= Q(name__iexact=tag)
    tags = (
        Tag.objects.filter(lookup)
        .annotate(post_count=Count("posts", filter=post_filter, distinct=True))
        .filter(post_count__gt=0)[:SIDE_CANDIDATE_LIMIT]
    )
    wanted = {fold(tag) for tag in parsed.tags}
    ranked = []
    for tag in tags:
        if fold(tag.name) in wanted:
            score, matched = 100.0, []
        else:
            score, matched = _name_score(parsed, [tag.name])
            if parsed.terms and fold(tag.name) in {fold(t.label) for t in parsed.terms}:
                score = max(score, 60.0)
        if not score:
            continue
        tag.search_score = score + 2.0 * math.log1p(tag.post_count)
        ranked.append(tag)
    ranked.sort(key=lambda tag: (-tag.search_score, tag.name))
    return _cut(ranked)


def search_forums(parsed, *, include_nsfw, hidden_category_slugs=()):
    if not parsed.terms:
        return []
    ranked = []
    for category in Category.objects.filter(is_active=True).select_related("parent"):
        if category.slug in hidden_category_slugs or (category.parent_id and category.parent.slug in hidden_category_slugs):
            continue
        if category.is_adult and not include_nsfw:
            continue
        score, matched = _name_score(
            parsed, [category.name, str(category.localized_name)]
        )
        description = prepared(category.description)
        if not score and all(term.hits(description) for term in parsed.terms):
            # Below the cutoff whenever any forum name matches.
            score = 2.0
        if not score:
            continue
        category.search_score = score + (0.5 if category.parent_id is None else 0.0)
        ranked.append(category)
    ranked.sort(key=lambda category: (-category.search_score, category.sort_order))
    return _cut(ranked)


def _all_terms_q(parsed, fields):
    queryset_q = Q()
    for term in parsed.terms:
        term_q = Q()
        for value in term.db_values:
            for name in fields:
                term_q |= Q(**{f"{name}__icontains": value})
        queryset_q &= term_q
    return queryset_q


def search_knowledge(parsed):
    if not parsed.terms:
        return []
    pages = Page.objects.public().filter(
        _all_terms_q(parsed, ("title", "topic", "summary"))
    )[:SIDE_CANDIDATE_LIMIT]
    query = " ".join(parsed.words)
    ranked = []
    for page in pages:
        title, topic, summary = prepared(page.title), prepared(page.topic), prepared(page.summary)
        score = 0.0
        for term in parsed.terms:
            term_score = (
                3.0 * saturate(term.hits(title))
                + 2.0 * saturate(term.hits(topic))
                + saturate(term.hits(summary))
            )
            if not term_score:
                score = None
                break
            score += term_score
        if score is None:
            continue
        if " ".join(normalize_words(page.title)) == query:
            score += 10.0
        page.search_score = score
        page.search_title = highlight(
            page.title, [span for term in parsed.terms for span in term.spans(title)]
        )
        page.search_snippet = snippet(summary, parsed.terms)
        ranked.append(page)
    ranked.sort(key=lambda page: (-page.search_score, page.title))
    return _cut(ranked)


def search_sources(parsed):
    if not parsed.terms:
        return []
    entries = (
        SourceLibraryEntry.objects.filter(visibility=SourceLibraryEntry.Visibility.PUBLIC)
        .filter(_all_terms_q(parsed, ("title", "note", "site_name", "url")))
        .select_related("owner", "owner__profile")
        .annotate(usage_count=Count("post_sources", distinct=True))[:SIDE_CANDIDATE_LIMIT]
    )
    ranked = []
    for entry in entries:
        title, note = prepared(entry.title), prepared(entry.note)
        site = prepared(f"{entry.site_name} {entry.url}")
        score = 0.0
        for term in parsed.terms:
            term_score = (
                3.0 * saturate(term.hits(title))
                + saturate(term.hits(note))
                + 2.0 * saturate(term.hits(site))
            )
            if not term_score:
                score = None
                break
            score += term_score
        if score is None:
            continue
        entry.search_score = score + 0.3 * math.log1p(entry.usage_count)
        entry.search_title = highlight(
            entry.title, [span for term in parsed.terms for span in term.spans(title)]
        )
        ranked.append(entry)
    ranked.sort(key=lambda entry: -entry.search_score)
    return _cut(ranked)


def _vocabulary():
    key = f"search:public-vocabulary:{get_language() or 'en'}"
    words = cache.get(key)
    if words is not None:
        return words
    found = set()
    blogs = Post.objects.public_blogs()
    tags = Tag.objects.filter(posts__in=blogs).distinct()
    for name in tags.values_list("name", flat=True)[:5000]:
        found.update(normalize_words(name))
    for category in Category.objects.filter(is_active=True).exclude(
        Q(slug=ADULT_FORUM_SLUG) | Q(parent__slug=ADULT_FORUM_SLUG)
    ):
        found.update(normalize_words(category.name))
        found.update(normalize_words(str(category.localized_name)))
    for title in blogs.order_by("-created_at").values_list("title", flat=True)[:5000]:
        found.update(normalize_words(title))
    words = sorted(word for word in found if len(word) >= 3 and not word.isdigit())
    cache.set(key, words, VOCABULARY_CACHE_SECONDS)
    return words


def suggest_correction(parsed, term_counts):
    """A corrected query when a search word appears nowhere, else None."""
    replacements = {}
    for term, count in term_counts:
        if count or not term.can_correct:
            continue
        word = term.words[0]
        matches = get_close_matches(word, _vocabulary(), n=1, cutoff=0.75)
        if matches and matches[0] != word:
            replacements[term.raw] = matches[0]
    if not replacements:
        return None
    corrected = parsed.raw
    for raw, replacement in replacements.items():
        corrected = re.sub(
            r"(?<!\S)" + re.escape(raw) + r"(?!\S)", replacement, corrected, count=1
        )
    return corrected if corrected != parsed.raw else None
