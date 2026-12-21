from urllib.parse import urlencode

from django.contrib.auth.models import User
from django.db.models import Count, Q
from django.shortcuts import render

from ..forms.discovery import SEARCH_TABS, SearchForm
from ..models import Comment, Post
from ..search import (
    PostFilters,
    parse_query,
    search_comments,
    search_forums,
    search_knowledge,
    search_people,
    search_posts,
    search_sources,
    search_tags,
    suggest_correction,
)
from .common import post_queryset, request_shows_nsfw
from accounts.category_preferences import hidden_category_slugs

PAGE_SIZE = 20
PREVIEW_SIZE = 5


def _search_url(params, **changes):
    merged = {**params, **changes}
    return "?" + urlencode({key: value for key, value in merged.items() if value})


def _page_number(request):
    try:
        return max(1, int(request.GET.get("page", 1)))
    except (TypeError, ValueError):
        return 1


def _hydrate_posts(hits, include_nsfw):
    posts = post_queryset(include_nsfw=include_nsfw).in_bulk([hit.pk for hit in hits])
    hydrated = []
    for hit in hits:
        post = posts.get(hit.pk)
        if post is None:
            continue
        post.search = hit
        hydrated.append(post)
    return hydrated


def _hydrate_comments(hits):
    comments = (
        Comment.objects.select_related(
            "post",
            "post__category",
            "post__subcategory",
            "author",
            "author__profile__badge_preference",
            "author__billing_customer__subscription",
        )
        .in_bulk([hit.pk for hit in hits])
    )
    hydrated = []
    for hit in hits:
        comment = comments.get(hit.pk)
        if comment is None:
            continue
        comment.search = hit
        hydrated.append(comment)
    return hydrated


def _annotate_people(people):
    counts = dict(
        User.objects.filter(pk__in=[person.pk for person in people])
        .annotate(
            blog_count=Count(
                "posts",
                filter=Q(posts__deleted=False)
                & ~Q(posts__post_type=Post.PostType.TRACE),
            )
        )
        .values_list("pk", "blog_count")
    )
    for person in people:
        person.blog_count = counts.get(person.pk, 0)
    return people


def _run(parsed, filters, *, include_nsfw, sort, show_all):
    blogs = search_posts(
        parsed, filters, include_nsfw=include_nsfw, sort=sort, show_all=show_all
    )
    comments = search_comments(
        parsed, filters, include_nsfw=include_nsfw, sort=sort, show_all=show_all
    )
    people = search_people(parsed)
    tags = search_tags(parsed, include_nsfw=include_nsfw, hidden_category_slugs=filters.hidden_category_slugs)
    forums = search_forums(parsed, include_nsfw=include_nsfw, hidden_category_slugs=filters.hidden_category_slugs)
    knowledge = search_knowledge(parsed)
    sources = search_sources(parsed)
    return {
        "blogs": blogs,
        "comments": comments,
        "people": people,
        "tags": tags,
        "forums": forums,
        "knowledge": knowledge,
        "sources": sources,
        "counts": {
            "all": blogs.count
            + comments.count
            + len(people)
            + len(tags)
            + len(forums)
            + len(knowledge)
            + len(sources),
            "blogs": blogs.count,
            "comments": comments.count,
            "people": len(people),
            "topics": len(tags) + len(forums),
            "knowledge": len(knowledge),
            "sources": len(sources),
        },
    }


def _direct_hits(parsed, results):
    """Exact matches for the whole query: the place the searcher most likely means."""
    if not parsed.terms:
        return []
    direct = []
    for tag in results["tags"][:1]:
        if tag.search_score >= 100:
            direct.append(("tag", tag))
    for forum in results["forums"][:1]:
        if forum.search_score >= 100:
            direct.append(("forum", forum))
    for person in results["people"][:1]:
        if person.search_score >= 100:
            direct.append(("person", person))
    for page in results["knowledge"][:1]:
        if page.search_score >= 10 and len(parsed.terms) <= 3:
            direct.append(("page", page))
    return direct


def search(request):
    form = SearchForm(request.GET or None, request=request)
    form.is_valid()
    data = getattr(form, "cleaned_data", {})
    raw_query = (data.get("q") or "").strip()
    tab = data.get("tab") or "all"
    sort = data.get("sort") or "relevance"
    filters = PostFilters(
        forum=data.get("forum"),
        post_type=data.get("type") or "",
        period=data.get("period") or "",
        hidden_category_slugs=tuple(hidden_category_slugs(request)),
    )
    show_all = request.GET.get("all") == "1"
    exact = request.GET.get("exact") == "1"
    include_nsfw = request_shows_nsfw(request)

    params = {
        "q": raw_query,
        "tab": tab if tab != "all" else "",
        "forum": filters.forum.slug if filters.forum else "",
        "type": filters.post_type,
        "period": filters.period,
        "sort": sort if sort != "relevance" else "",
    }
    context = {
        "form": form,
        "query": raw_query,
        "tab": tab,
        "sort": sort,
        "filters_active": bool(filters.forum or filters.post_type or filters.period),
        "show_all": show_all,
    }

    parsed = parse_query(raw_query)
    if parsed.is_empty and not filters.forum:
        context["unknown_filters"] = parsed.unknown
        return render(request, "discussions/search.html", context)

    run_kwargs = {"include_nsfw": include_nsfw, "sort": sort, "show_all": show_all}
    results = _run(parsed, filters, **run_kwargs)
    correction = None if exact else suggest_correction(
        parsed, results["blogs"].term_counts
    )
    corrected_from = None
    # A typo that leaves no blog is corrected automatically, with a way back.
    if correction and not results["blogs"].count:
        corrected = parse_query(correction)
        corrected_results = _run(corrected, filters, **run_kwargs)
        if corrected_results["blogs"].count:
            corrected_from = raw_query
            parsed, results = corrected, corrected_results
            params["q"] = correction
            correction = None

    page = _page_number(request)
    blog_hits = results["blogs"].hits
    comment_hits = results["comments"].hits
    if tab == "blogs":
        page_hits = blog_hits[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
        has_next = len(blog_hits) > page * PAGE_SIZE
    elif tab == "comments":
        page_hits = comment_hits[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
        has_next = len(comment_hits) > page * PAGE_SIZE
    else:
        page_hits, has_next = [], False

    posts = _hydrate_posts(
        page_hits if tab == "blogs" else blog_hits[:PREVIEW_SIZE * 2],
        include_nsfw,
    ) if tab in {"all", "blogs"} else []
    comments = _hydrate_comments(
        page_hits if tab == "comments" else comment_hits[:3]
    ) if tab in {"all", "comments"} else []

    people_limit = None if tab == "people" else PREVIEW_SIZE
    side_limit = None if tab in {"topics", "knowledge", "sources"} else PREVIEW_SIZE
    tabs = [
        {
            "key": key,
            "label": label,
            "count": results["counts"][key],
            "url": _search_url(params, tab=key if key != "all" else ""),
        }
        for key, label in SEARCH_TABS
    ]

    context.update(
        {
            "query": params["q"],
            "parsed": parsed,
            "tabs": tabs,
            "counts": results["counts"],
            "posts": posts,
            "comments": comments,
            "people": _annotate_people(results["people"][:people_limit]),
            "tags": results["tags"][:side_limit],
            "forums": results["forums"][:side_limit],
            "knowledge": results["knowledge"][:side_limit],
            "sources": results["sources"][:side_limit],
            "direct_hits": _direct_hits(parsed, results) if tab == "all" else [],
            "hidden_blogs": results["blogs"].hidden,
            "hidden_comments": results["comments"].hidden,
            "truncated": results["blogs"].truncated or results["comments"].truncated,
            "term_counts": results["blogs"].term_counts,
            "correction": correction,
            "correction_url": _search_url(params, q=correction) if correction else "",
            "corrected_from": corrected_from,
            "exact_url": _search_url(params, q=corrected_from, exact="1")
            if corrected_from
            else "",
            "show_all_url": _search_url(params, all="1"),
            "chips": [
                {"label": chip.label, "url": _search_url(params, q=parsed.without(chip.raw))}
                for chip in parsed.chips
            ],
            "term_links": [
                {
                    "label": term.label,
                    "count": count,
                    "url": _search_url(params, q=parsed.without(term.raw)),
                }
                for term, count in results["blogs"].term_counts
            ],
            "unknown_filters": parsed.unknown,
            "page": page,
            "previous_url": _search_url(params, page=page - 1 if page > 2 else "")
            if page > 1
            else "",
            "next_url": _search_url(params, page=page + 1) if has_next else "",
            "tab_url": {key: _search_url(params, tab=key) for key, _label in SEARCH_TABS},
            "clear_filters_url": _search_url(
                params, forum="", type="", period="", sort=""
            ),
        }
    )
    return render(request, "discussions/search.html", context)
