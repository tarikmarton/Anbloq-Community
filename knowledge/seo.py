from django.db.models import Min
from django.urls import reverse
from django.utils.translation import gettext as _

from anbloq.seo import absolute_url

from .models import PageRevision

WIKIPEDIA_LICENSE = "https://creativecommons.org/licenses/by-sa/4.0/"


def _graph(request, item, crumbs):
    knowledge = (_("Knowledge"), reverse("knowledge"))
    return {
        "@context": "https://schema.org",
        "@graph": [
            item,
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": position,
                        "name": name,
                        "item": absolute_url(request, path),
                    }
                    for position, (name, path) in enumerate([knowledge, *crumbs], 1)
                ],
            },
        ],
    }


def forum_schema(request, forum, path, language, description, subject=None):
    name = subject.title_for(language) if subject else forum.name
    crumbs = [(forum.name, forum.url_for(language))]
    if subject:
        crumbs.append((name, path))
    return _graph(request, {
        "@type": "CollectionPage",
        "name": name,
        "url": absolute_url(request, path),
        "description": description,
        "inLanguage": language,
    }, crumbs)


def article_schema(request, page, topic, references):
    path = page.get_absolute_url()
    url = absolute_url(request, path)
    publisher = {"@type": "Organization", "name": "Anbloq", "url": absolute_url(request, "/")}
    article = {
        "@type": "Article",
        "headline": page.title,
        "url": url,
        "mainEntityOfPage": url,
        "dateModified": page.updated_at.isoformat(),
        "publisher": publisher,
    }
    if page.author:
        article["author"] = {
            "@type": "Person",
            "name": page.author.username,
            "url": absolute_url(request, reverse("profile", args=[page.author.username])),
        }
        first_approval = page.revisions.filter(status=PageRevision.Status.APPROVED).aggregate(
            first=Min("reviewed_at")
        )["first"]
        if first_approval:
            article["datePublished"] = first_approval.isoformat()
    else:
        article["datePublished"] = page.created_at.isoformat()
        article["author"] = (
            {"@type": "Organization", "name": "Wikipedia", "url": page.source_url}
            if page.wikipedia_title and page.source_url else publisher
        )
    if page.summary:
        article["description"] = page.summary
    if page.image_url:
        article["image"] = page.image_url
    if page.content_language:
        article["inLanguage"] = page.content_language
    if page.source_url:
        article["isBasedOn"] = page.source_url
    if page.wikipedia_title:
        article["license"] = WIKIPEDIA_LICENSE
    if references:
        article["citation"] = list(dict.fromkeys(source["url"] for source in references))

    crumbs = [(page.title, path)]
    if topic:
        forum = topic.group.forum
        crumbs.insert(0, (forum.name, forum.url_for(page.content_language)))
        article["articleSection"] = topic.group.title_for(page.content_language)
        if forum.has_subject_directory:
            crumbs.insert(1, (article["articleSection"], topic.group.url_for(page.content_language)))
    return _graph(request, article, crumbs)
