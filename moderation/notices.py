"""Emails required by the Digital Services Act.

- Art. 16(4): confirm receipt of a notice to the person who sent it.
- Art. 16(5): tell that person what was decided.
- Art. 17: give the author a statement of reasons when content is removed.
"""

from logging import getLogger

from django.conf import settings
from django.core.mail import EmailMessage
from django.utils.translation import gettext as _


logger = getLogger(__name__)


def _send(recipient, subject, body):
    if not recipient:
        return
    try:
        EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, [recipient], reply_to=[settings.PROVIDER_EMAIL]).send()
    except Exception:
        logger.exception("Could not send moderation notice")


def _absolute(path):
    return f"{settings.SITE_URL}{path}" if settings.SITE_URL else path


def report_recipient(report):
    if report.reporter_id and report.reporter.email:
        return report.reporter.email
    return report.reporter_email


def _target_url(report):
    target = report.post or (report.comment.post if report.comment_id else None)
    return _content_url(target, report.comment_id) if target else ""


def _content_url(post, comment_id=None):
    url = _absolute(post.get_absolute_url())
    return f"{url}?comment={comment_id}#comment-{comment_id}" if comment_id else url


def send_report_receipt(report):
    body = _(
        "We received your report about this content:\n%(url)s\n\n"
        "Reason: %(reason)s\n\n"
        "We review every report and will tell you our decision by email."
    ) % {"url": _target_url(report), "reason": report.get_reason_display()}
    _send(report_recipient(report), _("Anbloq: report received"), body)


def send_report_decision(report):
    if report.status == report.Status.ACTIONED:
        decision = _("We acted on the reported content.")
    else:
        decision = _("We reviewed the reported content and did not remove it.")
    body = _(
        "We have decided on your report about this content:\n%(url)s\n\n"
        "%(decision)s\n\n"
        "If you disagree, reply to this email or contact us through the address in the imprint."
    ) % {"url": _target_url(report), "decision": decision}
    _send(report_recipient(report), _("Anbloq: decision on your report"), body)


def send_removal_statement(content, kind):
    """Statement of reasons to the author of removed content (DSA Art. 17)."""
    post = content if kind == "post" else content.post
    body = _(
        "Your %(kind)s on Anbloq was removed.\n\n"
        "Content: %(url)s\n"
        "Reason: %(reason)s\n"
        "Decided: by a moderator after review.\n\n"
        "The content is hidden and an archive placeholder with the reason stays visible. "
        "If you think this decision is wrong, reply to this email or contact us through "
        "the address in the imprint. You can also turn to an out-of-court dispute settlement "
        "body or a court."
    ) % {
        "kind": _("blog") if kind == "post" else _("comment"),
        "url": _content_url(post, content.pk if kind == "comment" else None),
        "reason": content.get_removed_reason_display(),
    }
    _send(content.author.email, _("Anbloq: your content was removed"), body)
