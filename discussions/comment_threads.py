"""Page comments in thread order without recursive templates or queries."""
from collections import defaultdict

from django.core.paginator import Paginator
from django.db.models import Count, Q

from .models import Comment


def comment_page(post, params, user):
    relations = list(post.comments.order_by("created_at", "pk").values_list("pk", "parent_comment_id"))
    ids = {pk for pk, parent in relations}
    children = defaultdict(list)
    for pk, parent in relations:
        children[parent if parent in ids else None].append(pk)
    ordered, visited = [], set()

    def walk(start):
        stack = [(start, 0)]
        while stack:
            pk, depth = stack.pop()
            if pk in visited:
                continue
            visited.add(pk)
            ordered.append((pk, depth))
            stack.extend((child, depth + 1) for child in reversed(children[pk]))

    for pk in children[None]:
        walk(pk)
    for pk, parent in relations:
        if pk not in visited:
            walk(pk)
    page_number = params.get("comment_page", 1)
    target = str(params.get("comment", ""))
    if target.isdecimal():
        for index, (pk, depth) in enumerate(ordered):
            if str(pk) == target:
                page_number = index // 50 + 1
                break
    page = Paginator(ordered, 50).get_page(page_number)
    comments = Comment.objects.filter(pk__in=[pk for pk, depth in page.object_list]).select_related(
        "author", "author__profile__badge_preference", "author__billing_customer__subscription",
        "parent_comment__author", "quoted_comment__author",
    ).prefetch_related("images")
    by_id = {comment.pk: comment for comment in comments}
    vote_fields = (("upvote", Comment.upvotes), ("downvote", Comment.downvotes))
    for comment in by_id.values():
        comment.vote_counts = {"upvote": 0, "downvote": 0}
        comment.user_vote = ""
    for kind, field in vote_fields:
        tallies = (
            field.through.objects.filter(comment_id__in=by_id)
            .values("comment_id")
            .annotate(total=Count("pk"), viewer_votes=Count("pk", filter=Q(user_id=user.pk)))
        )
        for tally in tallies:
            comment = by_id[tally["comment_id"]]
            comment.vote_counts[kind] = tally["total"]
            if tally["viewer_votes"]:
                comment.user_vote = kind
    objects = []
    for pk, depth in page.object_list:
        comment = by_id[pk]
        comment.thread_indent = min(depth, 3)
        objects.append(comment)
    page.object_list = objects
    return page
