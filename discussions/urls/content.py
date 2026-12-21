from django.urls import path

from discussions import views
from discussions.views.editor import editor_link_preview, editor_media_config, post_link_preview, preview_post
from discussions.feeds import ForumFeed, LatestBlogsFeed, MemberFeed, TagFeed, atom

urlpatterns = [
    path("", views.home, name="home"),
    path("content-settings/", views.guest_content_settings, name="guest_content_settings"),
    path("archive/", views.archive, name="archive"),
    path("archive/traces/", views.archive, {"preset": "traces"}, name="archive_traces"),
    path(
        "archive/on-this-day/",
        views.archive,
        {"preset": "on_this_day"},
        name="archive_on_this_day",
    ),
    path("archive/oldest/", views.archive, {"preset": "oldest"}, name="archive_oldest"),
    path(
        "archive/revived/", views.archive, {"preset": "revived"}, name="archive_revived"
    ),
    path(
        "archive/controversial/",
        views.archive,
        {"preset": "controversial"},
        name="archive_controversial",
    ),
    path("archive/ruins/", views.archive, {"preset": "ruins"}, name="archive_ruins"),
    path("search/", views.search, name="search"),
    path("blogs/new/", views.create_post, name="create_post"),
    path("blogs/editor/preview/", preview_post, name="preview_post"),
    path("blogs/editor/media-config/", editor_media_config, name="editor_media_config"),
    path("blogs/editor/link-preview/", editor_link_preview, name="editor_link_preview"),
    path("traces/new/", views.create_trace, name="create_trace"),
    path("traces/<int:pk>/seen/", views.mark_trace_seen, name="mark_trace_seen"),
    path("traces/<int:pk>/delete/", views.delete_trace, name="delete_trace"),
    path("blogs/<slug:slug>/", views.post_detail, name="post_detail"),
    path("blogs/<slug:slug>/edit/", views.edit_post, name="edit_post"),
    path("blogs/<slug:slug>/link-preview/", post_link_preview, name="post_link_preview"),
    path("blogs/<slug:slug>/delete/", views.delete_post, name="delete_post"),
    path("comments/<int:pk>/delete/", views.delete_comment, name="delete_comment"),
    path("comments/<int:pk>/vote/", views.toggle_comment_vote, name="toggle_comment_vote"),
    path(
        "blogs/<slug:slug>/upvote/",
        views.toggle_post_vote,
        {"vote_type": "upvote"},
        name="toggle_upvote",
    ),
    path(
        "blogs/<slug:slug>/downvote/",
        views.toggle_post_vote,
        {"vote_type": "downvote"},
        name="toggle_downvote",
    ),
    path("blogs/<slug:slug>/report/", views.report_post, name="report_post"),
    path("blogs/<slug:slug>/save/", views.toggle_save, name="toggle_save"),
    path("blogs/<slug:slug>/pdf/", views.post_pdf, name="post_pdf"),
    path("blogs/<slug:slug>/share.png", views.post_share_image, name="post_share_image"),
    path("blogs/<slug:slug>/poll/vote/", views.vote_in_poll, name="post_poll_vote"),
    # Legacy compatibility for links created before blogs became canonical.
    path("posts/new/", views.create_post),
    path("posts/<slug:slug>/", views.post_detail),
    path("posts/<slug:slug>/edit/", views.edit_post),
    path("posts/<slug:slug>/delete/", views.delete_post),
    path("posts/<slug:slug>/upvote/", views.toggle_post_vote, {"vote_type": "upvote"}),
    path(
        "posts/<slug:slug>/downvote/", views.toggle_post_vote, {"vote_type": "downvote"}
    ),
    path("posts/<slug:slug>/report/", views.report_post),
    path("posts/<slug:slug>/save/", views.toggle_save),
    path("categories/<slug:slug>/", views.category_detail, name="category"),
    path("tags/<slug:slug>/", views.tag_detail, name="tag_detail"),
    path("feeds/latest/", LatestBlogsFeed(), name="feed_latest"),
    path("feeds/latest/atom/", atom(LatestBlogsFeed)(), name="feed_latest_atom"),
    path("feeds/forums/<slug:slug>/", ForumFeed(), name="feed_forum"),
    path("feeds/forums/<slug:slug>/atom/", atom(ForumFeed)(), name="feed_forum_atom"),
    path("feeds/tags/<slug:slug>/", TagFeed(), name="feed_tag"),
    path("feeds/tags/<slug:slug>/atom/", atom(TagFeed)(), name="feed_tag_atom"),
    path("feeds/users/<str:username>/", MemberFeed(), name="feed_member"),
    path("feeds/users/<str:username>/atom/", atom(MemberFeed)(), name="feed_member_atom"),
]
