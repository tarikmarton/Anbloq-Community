from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from datetime import timezone as datetime_timezone
from html import unescape
from typing import Iterable
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.db.models import Q
from django.utils import timezone

from discussions.models import Category, Tag

from .models import (
    ExternalImportRule,
    ExternalImportRun,
    ExternalSource,
    ExternalThread,
)

USER_AGENT = "AnbloqSourceImporter/1.0 (+https://anbloq.example/sources)"
HN_SEARCH_URL = "https://hn.algolia.com/api/v1/search_by_date"
STACK_EXCHANGE_SEARCH_URL = "https://api.stackexchange.com/2.3/search/advanced"

DEFAULT_IMPORT_RULES = [
    {
        "name": "Daily Hacker News politics and AI sources",
        "source_slug": "hacker-news",
        "query": "politics, AI, regulation, platforms, cybersecurity",
        "search_terms": [
            "AI regulation",
            "election",
            "platform governance",
            "cybersecurity",
            "open source",
            "antitrust",
        ],
        "category": "technology",
        "tags": ["AI", "Regulation", "Platforms", "Cybersecurity"],
        "min_external_score": 15,
        "min_comment_count": 10,
        "daily_limit": 14,
        "lookback_days": 2,
    },
    {
        "name": "Daily Stack Exchange durable technical sources",
        "source_slug": "stack-exchange",
        "query": "security, software, machine learning, architecture",
        "search_terms": [
            "security",
            "machine-learning",
            "software-architecture",
            "python",
            "database",
        ],
        "category": "technology",
        "tags": ["Software", "Security", "AI", "Archive"],
        "min_external_score": 3,
        "min_comment_count": 1,
        "daily_limit": 6,
        "lookback_days": 7,
    },
]

RISK_PATTERNS = [
    "credit card dump",
    "doxx",
    "fullz",
    "leaked password",
    "malware download",
    "private address",
    "swatting",
]

TOPIC_WEIGHTS = {
    "election": 18,
    "democracy": 18,
    "regulation": 16,
    "geopolitics": 16,
    "policy": 14,
    "antitrust": 14,
    "ai": 14,
    "artificial intelligence": 14,
    "cybersecurity": 12,
    "security": 10,
    "platform": 10,
    "open source": 8,
    "market": 8,
    "gaming": 8,
}


@dataclass(frozen=True)
class SourceCandidate:
    external_id: str
    author_handle: str
    source_url: str
    title: str
    short_excerpt: str
    published_at: datetime | None
    external_score: int
    external_comment_count: int
    external_last_activity_at: datetime | None
    matched_terms: list[str]


def seed_default_import_rules() -> int:
    created = 0
    for rule_data in DEFAULT_IMPORT_RULES:
        try:
            source = ExternalSource.objects.get(
                slug=rule_data["source_slug"], active=True
            )
        except ExternalSource.DoesNotExist:
            continue
        category = Category.objects.filter(
            slug=rule_data["category"],
            parent__isnull=True,
            is_active=True,
        ).first()
        rule, was_created = ExternalImportRule.objects.update_or_create(
            name=rule_data["name"],
            defaults={
                "source": source,
                "query": rule_data["query"],
                "search_terms": rule_data["search_terms"],
                "category": category,
                "min_external_score": rule_data["min_external_score"],
                "min_comment_count": rule_data["min_comment_count"],
                "daily_limit": rule_data["daily_limit"],
                "lookback_days": rule_data["lookback_days"],
                "active": True,
            },
        )
        tags = [Tag.objects.get_or_create(name=name)[0] for name in rule_data["tags"]]
        rule.tags.set(tags)
        created += int(was_created)
    return created


def import_daily_sources(limit: int = 20) -> dict[str, int]:
    seed_default_import_rules()
    totals = {"found": 0, "created": 0, "skipped": 0}
    remaining = limit
    rules = ExternalImportRule.objects.filter(
        active=True, source__active=True
    ).select_related("source", "category", "subcategory")

    for rule in rules:
        if remaining <= 0:
            break
        rule_limit = min(rule.daily_limit, remaining)
        result = import_sources_for_rule(rule, limit=rule_limit)
        totals["found"] += result["found"]
        totals["created"] += result["created"]
        totals["skipped"] += result["skipped"]
        remaining -= result["created"]

    return totals


def import_sources_for_rule(
    rule: ExternalImportRule, limit: int | None = None
) -> dict[str, int]:
    run = ExternalImportRun.objects.create(rule=rule)
    limit = limit or rule.daily_limit
    candidates = []
    created = 0
    skipped = 0

    try:
        candidates = list(fetch_candidates(rule))
        for candidate in sorted(candidates, key=archive_score, reverse=True):
            if created >= limit:
                break
            if not is_usable_candidate(candidate):
                skipped += 1
                continue
            thread, was_created = create_or_update_thread(rule, run, candidate)
            if was_created:
                thread.tags.set(list(rule.tags.all()) + tags_for_candidate(candidate))
                created += 1
            else:
                skipped += 1

        run.status = ExternalImportRun.Status.SUCCESS
    except Exception as exc:  # pragma: no cover - exercised by live importer failures.
        run.status = ExternalImportRun.Status.FAILED
        run.error_message = str(exc)[:2000]
    finally:
        now = timezone.now()
        run.finished_at = now
        run.candidates_found = len(candidates)
        run.created_count = created
        run.skipped_count = skipped
        run.save(
            update_fields=[
                "status",
                "finished_at",
                "candidates_found",
                "created_count",
                "skipped_count",
                "error_message",
            ]
        )
        rule.last_run_at = now
        rule.save(update_fields=["last_run_at", "updated_at"])

    return {"found": len(candidates), "created": created, "skipped": skipped}


def fetch_candidates(rule: ExternalImportRule) -> Iterable[SourceCandidate]:
    slug = rule.source.slug
    if slug == "hacker-news":
        return fetch_hacker_news_candidates(rule)
    if slug == "stack-exchange":
        return fetch_stack_exchange_candidates(rule)
    return []


def fetch_hacker_news_candidates(rule: ExternalImportRule) -> list[SourceCandidate]:
    candidates = []
    created_after = int(
        (timezone.now() - timedelta(days=rule.lookback_days)).timestamp()
    )
    terms = normalized_terms(rule)
    for term in terms:
        params = {
            "tags": "story",
            "query": term,
            "hitsPerPage": 20,
            "numericFilters": f"points>={rule.min_external_score},num_comments>={rule.min_comment_count},created_at_i>{created_after}",
        }
        data = fetch_json(f"{HN_SEARCH_URL}?{urlencode(params)}")
        for hit in data.get("hits", []):
            object_id = str(hit.get("objectID") or "").strip()
            title = clean_text(hit.get("title") or hit.get("story_title") or "")
            if not object_id or not title:
                continue
            story_url = hit.get("url") or ""
            points = int(hit.get("points") or 0)
            comments = int(hit.get("num_comments") or 0)
            excerpt = (
                f"Hacker News discussion with {comments} comments and {points} points."
            )
            if story_url:
                excerpt = f"{excerpt} Linked story: {story_url}"
            candidates.append(
                SourceCandidate(
                    external_id=object_id,
                    author_handle=clean_text(hit.get("author") or ""),
                    source_url=f"https://news.ycombinator.com/item?id={object_id}",
                    title=title,
                    short_excerpt=excerpt[:1200],
                    published_at=parse_datetime(hit.get("created_at")),
                    external_score=points,
                    external_comment_count=comments,
                    external_last_activity_at=parse_datetime(hit.get("created_at")),
                    matched_terms=[term],
                )
            )
        time.sleep(0.1)
    return dedupe_candidates(candidates)


def fetch_stack_exchange_candidates(rule: ExternalImportRule) -> list[SourceCandidate]:
    candidates = []
    from_date = int((timezone.now() - timedelta(days=rule.lookback_days)).timestamp())
    for term in normalized_terms(rule):
        params = {
            "order": "desc",
            "sort": "activity",
            "site": "stackoverflow",
            "pagesize": 20,
            "fromdate": from_date,
            "q": term,
        }
        data = fetch_json(f"{STACK_EXCHANGE_SEARCH_URL}?{urlencode(params)}")
        for item in data.get("items", []):
            question_id = str(item.get("question_id") or "").strip()
            title = clean_text(item.get("title") or "")
            link = item.get("link") or ""
            if not question_id or not title or not link:
                continue
            score = int(item.get("score") or 0)
            answers = int(item.get("answer_count") or 0)
            tags = ", ".join(item.get("tags") or [])
            excerpt = f"Stack Exchange question with {answers} answers and score {score}. Tags: {tags}."
            candidates.append(
                SourceCandidate(
                    external_id=question_id,
                    author_handle=clean_text(
                        (item.get("owner") or {}).get("display_name") or ""
                    ),
                    source_url=link,
                    title=title,
                    short_excerpt=excerpt[:1200],
                    published_at=parse_unix_datetime(item.get("creation_date")),
                    external_score=score,
                    external_comment_count=answers,
                    external_last_activity_at=parse_unix_datetime(
                        item.get("last_activity_date")
                    ),
                    matched_terms=[term],
                )
            )
        time.sleep(0.1)
    return dedupe_candidates(candidates)


def create_or_update_thread(
    rule: ExternalImportRule, run: ExternalImportRun, candidate: SourceCandidate
):
    existing = ExternalThread.objects.filter(
        Q(source_url=candidate.source_url)
        | Q(platform=rule.source.name, external_id=candidate.external_id)
    ).first()
    now = timezone.now()
    defaults = {
        "source": rule.source,
        "platform": rule.source.name,
        "external_id": candidate.external_id,
        "author_handle": candidate.author_handle[:120],
        "title": candidate.title[:240],
        "short_excerpt": candidate.short_excerpt[:1200],
        "published_at": candidate.published_at,
        "last_seen_at": now,
        "status": ExternalThread.Status.AVAILABLE,
        "license_note": rule.source.default_license_note,
        "import_method": ExternalThread.ImportMethod.API,
        "review_status": ExternalThread.ReviewStatus.APPROVED,
        "import_rule": rule,
        "import_run": run,
        "matched_terms": candidate.matched_terms,
        "archive_score": archive_score(candidate),
        "external_score": max(candidate.external_score, 0),
        "external_comment_count": max(candidate.external_comment_count, 0),
        "external_last_activity_at": candidate.external_last_activity_at,
        "last_checked_at": now,
        "category": rule.category,
        "subcategory": rule.subcategory,
    }
    if existing:
        for field, value in defaults.items():
            setattr(existing, field, value)
        existing.save()
        return existing, False
    return ExternalThread.objects.create(
        source_url=candidate.source_url, **defaults
    ), True


def is_usable_candidate(candidate: SourceCandidate) -> bool:
    if not candidate.title or not candidate.source_url.startswith("https://"):
        return False
    text = f"{candidate.title} {candidate.short_excerpt}".lower()
    return not any(pattern in text for pattern in RISK_PATTERNS)


def archive_score(candidate: SourceCandidate) -> int:
    text = f"{candidate.title} {' '.join(candidate.matched_terms)}".lower()
    topic_score = sum(weight for term, weight in TOPIC_WEIGHTS.items() if term in text)
    activity_score = min(candidate.external_comment_count * 2, 40) + min(
        max(candidate.external_score, 0) // 5, 30
    )
    return min(topic_score + activity_score, 100)


def tags_for_candidate(candidate: SourceCandidate) -> list[Tag]:
    tags = []
    text = f"{candidate.title} {' '.join(candidate.matched_terms)}".lower()
    for term in TOPIC_WEIGHTS:
        if term in text:
            name = term.title() if term != "ai" else "AI"
            tag, _ = Tag.objects.get_or_create(name=name[:60])
            tags.append(tag)
    return tags


def normalized_terms(rule: ExternalImportRule) -> list[str]:
    terms = [str(term).strip() for term in rule.search_terms if str(term).strip()]
    if not terms and rule.query:
        terms = [part.strip() for part in re.split(r"[,;]", rule.query) if part.strip()]
    return terms or [rule.source.name]


def dedupe_candidates(candidates: list[SourceCandidate]) -> list[SourceCandidate]:
    seen = set()
    unique = []
    for candidate in candidates:
        key = (candidate.source_url, candidate.external_id)
        if key in seen:
            continue
        seen.add(key)
        unique.append(candidate)
    return unique


def fetch_json(url: str) -> dict:
    request = Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    with urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", unescape(str(value))).strip()


def parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.astimezone(datetime_timezone.utc)


def parse_unix_datetime(value: int | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromtimestamp(int(value), tz=datetime_timezone.utc)
