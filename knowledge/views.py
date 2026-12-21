from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.db.models import Case, Count, F, Prefetch, Q, Value, When
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods

from anbloq.ratelimit import consume_rate_limit
from anbloq.seo import requested_language
from discussions.views.common import post_queryset, request_shows_nsfw

from .content import article_document
from .models import KnowledgeForum, Page
from .seo import WIKIPEDIA_LICENSE, article_schema, forum_schema
from .wikipedia import (
    IMPORT_VERSION,
    SUPPORTED_LANGUAGES,
    WikipediaImportError,
    fetch_wikipedia_summary,
)

IMPORT_RATE_LIMIT = 10
IMPORT_RATE_WINDOW_SECONDS = 60 * 60
READING_WORDS_PER_MINUTE = 200


def _knowledge_language(request):
    language = request.LANGUAGE_CODE.split("-")[0].lower()
    return language if language in SUPPORTED_LANGUAGES else "en"


def _article_title(request):
    if request.method == "POST":
        return request.POST.get("title", "").strip()[:300]
    return request.GET.get("title", "").strip()[:300]


def _published_wikipedia_page(title, language):
    return Page.objects.public().filter(
        wikipedia_language=language,
        wikipedia_title=title,
    ).first()


def _import_rate_limited(request):
    return consume_rate_limit(
        f"knowledge-wiki-import:{request.user.pk}",
        IMPORT_RATE_LIMIT,
        IMPORT_RATE_WINDOW_SECONDS,
    )


@transaction.atomic
def _apply_wikipedia_article(page, article):
    page = Page.objects.select_for_update().get(pk=page.pk)
    if page.revisions.exists():
        return page
    page.title = article["title"][:140]
    page.topic = _("Reference")
    page.summary = article["summary"]
    page.sections = article["sections"]
    page.source_url = article["source_url"]
    page.image_url = article.get("image_url", "")
    page.image_width = article.get("image_width")
    page.image_height = article.get("image_height")
    page.wikipedia_import_version = article["import_version"]
    page.published = True
    page.save()
    return page


def knowledge(request):
    language = _knowledge_language(request)
    language_match = (
        Q(wikipedia_language=language)
        | Q(wikipedia_language="", article_language__in=["", language])
    )
    query = request.GET.get("q", "").strip()[:180]
    forums = _knowledge_forums()
    wikipedia_url = ""
    pages = Page.objects.public().defer("content_html", "facts")
    if query:
        knowledge_pages = _search_articles(pages, query, language_match)
        wikipedia_url = f"https://{language}.wikipedia.org/wiki/Special:Search?{urlencode({'search': query})}"
    else:
        knowledge_pages = list(
            pages.filter(language_match, knowledge_topic__isnull=True).order_by("-updated_at", "pk")[:6]
        )

    explicit_language = requested_language(request)
    import_url = reverse("knowledge_article")
    if explicit_language:
        import_url += f"?{urlencode({'lang': explicit_language})}"
    return render(
        request,
        "knowledge/knowledge.html",
        {
            "knowledge_language": language,
            "knowledge_languages": ",".join(sorted(SUPPORTED_LANGUAGES)),
            "knowledge_pages": knowledge_pages,
            "has_knowledge_pages": bool(knowledge_pages),
            "knowledge_query": query,
            "knowledge_forums": forums,
            "wikipedia_url": wikipedia_url,
            "knowledge_import_url": import_url,
        },
    )


def _search_articles(pages, query, language_match):
    pages = pages.filter(language_match | Q(knowledge_topic__isnull=False)).alias(
        catalogue_subjects=Case(
            When(
                Q(article_language="de") & ~Q(knowledge_topic__subjects_de=""),
                then=F("knowledge_topic__subjects_de"),
            ),
            default=F("knowledge_topic__subjects"),
        ),
        language_priority=Case(
            When(language_match, then=Value(0)),
            When(article_language="en", then=Value(1)),
            default=Value(2),
        ),
        title_priority=Case(
            When(title__iexact=query, then=Value(0)),
            When(title__istartswith=query, then=Value(1)),
            When(title__icontains=query, then=Value(2)),
            default=Value(3),
        ),
    )
    for term in query.split():
        pages = pages.filter(
            Q(title__icontains=term)
            | Q(summary__icontains=term)
            | Q(topic__icontains=term)
            | Q(catalogue_subjects__icontains=term)
        )
    results = []
    seen_topics = set()
    for page in pages.order_by(
        "title_priority", "language_priority", "sort_order", "title", "pk"
    ).iterator(chunk_size=24):
        if page.knowledge_topic_id:
            if page.knowledge_topic_id in seen_topics:
                continue
            seen_topics.add(page.knowledge_topic_id)
        results.append(page)
        if len(results) == 12:
            break
    return results


def _knowledge_forums():
    public_articles = Page.objects.public().values("pk")
    return KnowledgeForum.objects.annotate(
        topic_count=Count("groups__topics", distinct=True),
        article_count=Count(
            "groups__topics",
            filter=Q(groups__topics__articles__in=public_articles),
            distinct=True,
        ),
    )


def knowledge_forum(request, slug, subject=None):
    forums = list(_knowledge_forums().select_related("discussion_category"))
    forum = next((entry for entry in forums if entry.slug == slug), None)
    if forum is None or (subject and not forum.has_subject_directory):
        raise Http404
    preferred_language = requested_language(request)
    language = preferred_language
    if language not in forum.content_languages:
        language = forum.language
    description = forum.description_for(language)
    group_list = forum.groups.all()
    subject_group = get_object_or_404(group_list, slug=subject) if subject else None
    path = forum.url_for(language, subject=subject)
    groups = group_list.prefetch_related(Prefetch(
        "topics__articles",
        queryset=Page.objects.public().only(
            "slug", "article_language", "wikipedia_language", "knowledge_topic"
        ),
        to_attr="public_articles",
    ))
    if subject_group:
        groups = groups.filter(pk=subject_group.pk)
    elif forum.has_subject_directory:
        groups = ()
    subject_links = [
        {"slug": group.slug, "path": group.url_for(language), "title": group.title_for(language)}
        for group in group_list
    ] if forum.has_subject_directory and not subject_group else []
    for group in groups:
        group.display_title = group.title_for(language)
        for topic in group.topics.all():
            topic.display_title = topic.title_for(language)
            topic.display_subjects = topic.subjects_for(language)
            editions = {article.content_language: article for article in topic.public_articles}
            topic.public_article = (
                editions.get(language) or editions.get(forum.language) or next(iter(editions.values()), None)
            )
    return render(request, "knowledge/forum.html", {
        "forum": forum,
        "forum_tabs": [
            {"name": entry.name, "path": entry.url_for(preferred_language), "current": entry.pk == forum.pk}
            for entry in forums
        ],
        "groups": groups,
        "subject_links": subject_links,
        "subject_group": subject_group,
        "directory_heading": subject_group.title_for(language) if subject_group else forum.name,
        "forum_home_path": forum.url_for(language),
        "content_language": language,
        "forum_description": description,
        "forum_path": path,
        "language_versions": [
            {"code": code, "path": forum.url_for(code, subject=subject)} for code in forum.content_languages
        ],
        "primary_language_path": forum.url_for(forum.language, subject=subject),
        "forum_schema": forum_schema(request, forum, path, language, description, subject_group),
    })


@require_http_methods(["GET", "POST"])
def knowledge_article(request):
    title = _article_title(request)
    language = _knowledge_language(request)

    if not title:
        return redirect("knowledge")

    existing_page = _published_wikipedia_page(title, language)

    if request.method == "GET":
        if existing_page:
            return redirect(existing_page)
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        return render(
            request,
            "knowledge/knowledge_import.html",
            {
                "import_title": title,
                "knowledge_language": language,
                "knowledge_languages": ",".join(sorted(SUPPORTED_LANGUAGES)),
            },
        )

    return _import_wikipedia_article(request, title, language, existing_page)


@login_required
def _import_wikipedia_article(request, title, language, existing_page):
    protected_page = Page.objects.filter(
        wikipedia_language=language,
        wikipedia_title=title,
        revisions__isnull=False,
    ).first()
    if protected_page:
        return redirect(protected_page)
    if existing_page and existing_page.wikipedia_import_version >= IMPORT_VERSION:
        return redirect(existing_page)

    if _import_rate_limited(request):
        messages.error(
            request,
            _(
                "Too many Wikipedia imports. Please wait before importing another article."
            ),
        )
        return redirect("knowledge")

    try:
        article = fetch_wikipedia_summary(title, language)
    except WikipediaImportError:
        messages.error(
            request,
            _("This Wikipedia article could not be imported. Try another result."),
        )
        return redirect("knowledge")

    page = (
        existing_page
        or Page.objects.filter(
            wikipedia_language=article["language"],
            wikipedia_title=article["title"],
        ).first()
    )
    if page:
        _apply_wikipedia_article(page, article)
    else:
        page = Page.objects.create(
            title=article["title"][:140],
            topic=_("Reference"),
            summary=article["summary"],
            sections=article["sections"],
            source_url=article["source_url"],
            image_url=article.get("image_url", ""),
            image_width=article.get("image_width"),
            image_height=article.get("image_height"),
            wikipedia_language=article["language"],
            wikipedia_title=article["title"],
            wikipedia_import_version=article["import_version"],
            published=True,
        )
    return redirect(page)


def page_list(request):
    pages = Page.objects.public()
    context = {
        "pages": pages,
    }
    return render(request, "knowledge/pages.html", context)


def page_detail(request, slug):
    page = get_object_or_404(
        Page.objects.public().with_indexability().select_related(
            "author", "published_revision__reviewer", "published_revision__author",
            "knowledge_topic__group__forum__discussion_category",
        ),
        slug=slug,
    )
    document = article_document(page.content_html) if page.content_html else None
    article_sections = []
    for index, section in enumerate(page.sections, start=1):
        if not isinstance(section, dict):
            continue
        if not section.get("heading") and not section.get("body"):
            continue
        article_sections.append(
            {
                "id": f"chapter-{index}",
                "number": index,
                "heading": section.get("heading")
                or _("Chapter %(number)s") % {"number": index},
                "body": section.get("body", ""),
            }
        )
    if document:
        article_sections = document["headings"]
    word_count = len(page.summary.split()) + (
        len(document["text"].split())
        if document
        else sum(len(section["body"].split()) for section in article_sections)
    )
    reading_minutes = max(1, round(word_count / READING_WORDS_PER_MINUTE))
    topic = page.knowledge_topic
    related_pages = Page.objects.public().exclude(pk=page.pk)
    language_context = {"content_language": page.content_language}
    if topic:
        forum = topic.group.forum
        language = page.content_language
        related_pages = related_pages.filter(
            knowledge_topic__group=topic.group, article_language=page.article_language
        ).exclude(knowledge_topic=topic).order_by("knowledge_topic__number")
        language_context.update(
            forum_path=forum.url_for(language),
            group_title=topic.group.title_for(language),
            group_path=topic.group.url_for(language),
            group_language=language if language in forum.content_languages else forum.language,
        )
        if page.search_indexable:
            editions = Page.objects.indexable().filter(knowledge_topic=topic).only(
                "slug", "article_language", "wikipedia_language"
            )
            paths = {
                edition.content_language: edition.get_absolute_url()
                for edition in editions if edition.content_language
            }
            language_context["language_versions"] = [
                {"code": code, "path": paths[code]}
                for code in dict.fromkeys((*forum.content_languages, *paths))
                if code in paths
            ]
            language_context["primary_language_path"] = paths.get(forum.language, page.get_absolute_url())
    elif page.wikipedia_language:
        related_pages = related_pages.filter(
            Q(wikipedia_language=page.wikipedia_language)
            | Q(wikipedia_language="", article_language__in=["", page.wikipedia_language])
        )
    search_terms = [
        word.strip(". ,:;!?()[]{}".replace(" ", ""))
        for word in f"{page.title} {page.topic}".split()
        if len(word.strip(". ,:;!?()[]{}".replace(" ", ""))) >= 4
    ][:5]
    related_filter = Q()
    for term in search_terms:
        related_filter |= Q(title__icontains=term) | Q(content__icontains=term)
    public_discussions = post_queryset(include_nsfw=request_shows_nsfw(request), request=request)
    if topic and topic.group.forum.discussion_category_id:
        public_discussions = public_discussions.filter(category_id=topic.group.forum.discussion_category_id)
    related_discussions = public_discussions.filter(related_filter).distinct()[:6] if search_terms else ()
    context = {
        **language_context,
        "page": page,
        "knowledge_topic": topic,
        "article_schema": article_schema(request, page, topic, document["references"] if document else [])
        if page.search_indexable else None,
        "wikipedia_license": WIKIPEDIA_LICENSE,
        "article_sections": article_sections,
        "reading_minutes": reading_minutes,
        "related_pages": related_pages.only("slug", "title", "article_language", "wikipedia_language")[:6],
        "related_discussions": related_discussions,
        "document": document,
        "can_edit_article": bool(
            page.wikipedia_title
            or (request.user.is_authenticated and request.user.pk == page.author_id)
        ),
    }
    return render(request, "knowledge/page_detail.html", context)
