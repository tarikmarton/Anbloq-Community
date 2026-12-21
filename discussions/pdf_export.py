import html
import io
import logging
import re

from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from PIL import Image as PillowImage
from PIL import ImageOps, UnidentifiedImageError
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    Image,
    KeepTogether,
    ListFlowable,
    ListItem,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

logger = logging.getLogger(__name__)


def _escape(value):
    return html.escape("" if value is None else str(value), quote=True)


def _inline_markup(value):
    escaped = _escape(value)
    escaped = re.sub(r"`([^`]+)`", r'<font name="Courier">\1</font>', escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
    return re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", escaped)


def _local_date(value):
    if timezone.is_aware(value):
        value = timezone.localtime(value)
    return date_format(value, "DATE_FORMAT")


def _styles():
    base = getSampleStyleSheet()
    return {
        "eyebrow": ParagraphStyle(
            "PostEyebrow",
            parent=base["Normal"],
            fontSize=8,
            leading=11,
            spaceAfter=5,
            textColor=colors.HexColor("#777777"),
        ),
        "title": ParagraphStyle(
            "PostTitle",
            parent=base["Title"],
            fontSize=22,
            leading=28,
            alignment=TA_LEFT,
            spaceAfter=7,
            textColor=colors.HexColor("#17191b"),
        ),
        "meta": ParagraphStyle(
            "PostMeta",
            parent=base["Normal"],
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#5f6064"),
            spaceAfter=4,
        ),
        "body": ParagraphStyle(
            "PostBody",
            parent=base["Normal"],
            fontSize=10.5,
            leading=16,
            spaceAfter=8,
            textColor=colors.HexColor("#17191b"),
        ),
        "body_h2": ParagraphStyle(
            "PostBodyHeading2",
            parent=base["Heading2"],
            fontSize=16,
            leading=20,
            spaceBefore=8,
            spaceAfter=7,
            textColor=colors.HexColor("#17191b"),
        ),
        "body_h3": ParagraphStyle(
            "PostBodyHeading3",
            parent=base["Heading3"],
            fontSize=13,
            leading=17,
            spaceBefore=6,
            spaceAfter=5,
            textColor=colors.HexColor("#17191b"),
        ),
        "body_h4": ParagraphStyle(
            "PostBodyHeading4",
            parent=base["Heading4"],
            fontSize=11.5,
            leading=15,
            spaceBefore=5,
            spaceAfter=4,
            textColor=colors.HexColor("#17191b"),
        ),
        "quote": ParagraphStyle(
            "PostQuote",
            parent=base["Normal"],
            fontSize=10.5,
            leading=16,
            leftIndent=12,
            borderColor=colors.HexColor("#ffd100"),
            borderWidth=2,
            borderPadding=(4, 0, 4, 9),
            spaceBefore=3,
            spaceAfter=9,
            textColor=colors.HexColor("#444444"),
        ),
        "section": ParagraphStyle(
            "PostSection",
            parent=base["Heading2"],
            fontSize=14,
            leading=18,
            spaceBefore=12,
            spaceAfter=8,
            textColor=colors.HexColor("#17191b"),
        ),
        "caption": ParagraphStyle(
            "ImageCaption",
            parent=base["Normal"],
            fontSize=8.5,
            leading=12,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#666666"),
            spaceAfter=10,
        ),
        "source_title": ParagraphStyle(
            "SourceTitle",
            parent=base["Normal"],
            fontSize=10,
            leading=14,
            textColor=colors.HexColor("#17191b"),
            spaceAfter=2,
        ),
        "source_url": ParagraphStyle(
            "SourceUrl",
            parent=base["Normal"],
            fontSize=8,
            leading=11,
            textColor=colors.HexColor("#55565a"),
            wordWrap="CJK",
            spaceAfter=2,
        ),
        "source_note": ParagraphStyle(
            "SourceNote",
            parent=base["Normal"],
            fontSize=8.5,
            leading=12,
            textColor=colors.HexColor("#666666"),
            spaceAfter=7,
        ),
        "tags": ParagraphStyle(
            "PostTags",
            parent=base["Normal"],
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#55565a"),
            spaceAfter=4,
        ),
        "metric": ParagraphStyle(
            "PostMetric",
            parent=base["Normal"],
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#17191b"),
        ),
        "footer": ParagraphStyle(
            "PostFooter",
            parent=base["Normal"],
            fontSize=8,
            leading=11,
            textColor=colors.HexColor("#777777"),
            alignment=TA_CENTER,
        ),
    }


def _body_flowables(content, styles):
    story = []
    paragraph = []
    list_items = []
    list_type = None

    def flush_paragraph():
        if paragraph:
            story.append(
                Paragraph("<br/>".join(_inline_markup(line) for line in paragraph), styles["body"])
            )
            paragraph.clear()

    def flush_list():
        nonlocal list_type
        if list_items:
            items = [
                ListItem(Paragraph(_inline_markup(item), styles["body"]), leftIndent=8)
                for item in list_items
            ]
            story.append(
                ListFlowable(
                    items,
                    bulletType="1" if list_type == "ol" else "bullet",
                    leftIndent=18,
                    bulletFontSize=8,
                    spaceAfter=7,
                )
            )
            list_items.clear()
            list_type = None

    for line in str(content or "").splitlines():
        stripped = line.strip()
        if not stripped:
            flush_paragraph()
            flush_list()
            continue

        heading = re.match(r"^(#{1,3})\s+(.+)$", stripped)
        unordered = re.match(r"^[-*]\s+(.+)$", stripped)
        ordered = re.match(r"^\d+[.)]\s+(.+)$", stripped)
        quote = re.match(r"^>\s?(.+)$", stripped)

        if heading:
            flush_paragraph()
            flush_list()
            style_name = {
                1: "body_h2",
                2: "body_h3",
                3: "body_h4",
            }[len(heading.group(1))]
            story.append(Paragraph(_inline_markup(heading.group(2)), styles[style_name]))
        elif unordered:
            flush_paragraph()
            if list_type and list_type != "ul":
                flush_list()
            list_type = "ul"
            list_items.append(unordered.group(1))
        elif ordered:
            flush_paragraph()
            if list_type and list_type != "ol":
                flush_list()
            list_type = "ol"
            list_items.append(ordered.group(1))
        elif quote:
            flush_paragraph()
            flush_list()
            story.append(Paragraph(_inline_markup(quote.group(1)), styles["quote"]))
        else:
            flush_list()
            paragraph.append(line)

    flush_paragraph()
    flush_list()
    return story


def _metric_table(post, styles, width):
    metrics = [
        (_("Created"), _local_date(post.created_at)),
        (_("Last active"), _local_date(post.last_active_at)),
        (_("Lifespan"), _("%(count)s days") % {"count": post.lifespan_days}),
        (_("Replies"), post.visible_comment_count),
        (_("Participants"), post.visible_participant_count),
        (_("Revived"), post.revival_count),
        (_("Upvotes"), post.visible_upvote_count),
        (_("Downvotes"), post.visible_downvote_count),
    ]
    cells = [
        Paragraph(
            f'<font size="7" color="#777777">{_escape(label).upper()}</font>'
            f"<br/><b>{_escape(value)}</b>",
            styles["metric"],
        )
        for label, value in metrics
    ]
    rows = [cells[index : index + 4] for index in range(0, len(cells), 4)]
    table = Table(rows, colWidths=[width / 4] * 4, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f3f3f3")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#d3d3d3")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#dddddd")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return table


def _image_flowable(post_image, max_width, max_height):
    with post_image.image.open("rb") as source:
        with PillowImage.open(source) as opened:
            converted = ImageOps.exif_transpose(opened)
            converted.thumbnail((2400, 2400), PillowImage.Resampling.LANCZOS)
            if converted.mode in {"RGBA", "LA"}:
                rgba = converted.convert("RGBA")
                flattened = PillowImage.new("RGB", rgba.size, "white")
                flattened.paste(rgba, mask=rgba.getchannel("A"))
                converted = flattened
            elif converted.mode != "RGB":
                converted = converted.convert("RGB")

            width, height = converted.size
            image_buffer = io.BytesIO()
            converted.save(image_buffer, format="JPEG", quality=88, optimize=True)
            image_buffer.seek(0)

    scale = min(max_width / width, max_height / height, 1)
    return Image(image_buffer, width=width * scale, height=height * scale)


def _page_footer(canvas, doc):
    canvas.saveState()
    if doc.page == 1:
        canvas.setAuthor(doc.author_name)
        canvas.setTitle(doc.title)
        canvas.setSubject("Anbloq archive export")
    canvas.setStrokeColor(colors.HexColor("#d0d0d0"))
    canvas.setLineWidth(0.4)
    canvas.line(doc.leftMargin, 1.45 * cm, A4[0] - doc.rightMargin, 1.45 * cm)
    canvas.setFillColor(colors.HexColor("#777777"))
    canvas.setFont("Helvetica", 7.5)
    canvas.drawString(doc.leftMargin, 1.05 * cm, "ANBLOQ - ARCHIVE EXPORT")
    canvas.drawRightString(A4[0] - doc.rightMargin, 1.05 * cm, str(doc.page))
    canvas.restoreState()


def build_post_pdf(post, canonical_url):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=2.2 * cm,
        rightMargin=2.2 * cm,
        topMargin=2.2 * cm,
        bottomMargin=2 * cm,
        title=post.title,
    )
    styles = _styles()
    author_name = post.author.profile.display_name or post.author.username
    doc.author_name = author_name
    category_name = post.display_category.localized_name

    story = [
        Paragraph(
            _escape(category_name).upper(),
            styles["eyebrow"],
        ),
        Paragraph(_escape(post.title), styles["title"]),
        Paragraph(
            _("By %(author)s - published %(date)s")
            % {
                "author": _escape(author_name),
                "date": _escape(_local_date(post.created_at)),
            },
            styles["meta"],
        ),
    ]

    states = []
    if post.edited:
        states.append(_("Edited"))
    if post.locked:
        states.append(_("Locked"))
    if post.requires_adult_access:
        states.append(
            _("NSFW: %(reason)s") % {"reason": post.nsfw_reason}
            if post.nsfw_reason
            else _("NSFW")
        )
    if states:
        story.append(
            Paragraph(
                f"<b>{_escape(_('Status'))}:</b> {_escape(', '.join(states))}",
                styles["meta"],
            )
        )

    story.extend(
        [
            Spacer(1, 0.18 * cm),
            _metric_table(post, styles, doc.width),
            Spacer(1, 0.45 * cm),
            HRFlowable(
                width="100%",
                thickness=1,
                color=colors.HexColor("#d5d5d5"),
                spaceAfter=12,
            ),
        ]
    )
    story.extend(_body_flowables(post.content, styles))

    images = list(post.images.all())
    if images:
        for index, post_image in enumerate(images, start=1):
            image_parts = []
            if index == 1:
                image_parts.append(Paragraph(_("Images"), styles["section"]))
            try:
                image = _image_flowable(
                    post_image,
                    max_width=doc.width,
                    max_height=14.5 * cm,
                )
            except (
                OSError,
                ValueError,
                UnidentifiedImageError,
                PillowImage.DecompressionBombError,
            ):
                logger.warning(
                    "Could not include post image %s in PDF export.",
                    post_image.pk,
                    exc_info=True,
                )
                image_parts.append(
                    Paragraph(
                        _("Image %(number)s could not be loaded: %(name)s")
                        % {
                            "number": index,
                            "name": _escape(post_image.original_name),
                        },
                        styles["source_note"],
                    )
                )
                story.append(KeepTogether(image_parts))
                continue

            caption = post_image.alt_text or post_image.original_name
            image_parts.extend(
                [
                    image,
                    Spacer(1, 0.15 * cm),
                    Paragraph(
                        _("Image %(number)s: %(caption)s")
                        % {
                            "number": index,
                            "caption": _escape(caption),
                        },
                        styles["caption"],
                    ),
                ]
            )
            story.append(KeepTogether(image_parts))

    sources = list(post.sources.all())
    if sources:
        for index, source in enumerate(sources, start=1):
            url = _escape(source.source_url)
            title = source.title or source.source_platform or source.source_url
            source_parts = []
            if index == 1:
                source_parts.append(Paragraph(_("Sources"), styles["section"]))
            source_parts.extend(
                [
                    Paragraph(
                        f'<b>{index}. <link href="{url}" color="#55565a">'
                        f"{_escape(title)}</link></b>",
                        styles["source_title"],
                    ),
                    Paragraph(
                        f'<link href="{url}" color="#55565a">{url}</link>',
                        styles["source_url"],
                    ),
                ]
            )
            if source.source_platform:
                source_parts.append(
                    Paragraph(
                        _("Platform: %(platform)s")
                        % {"platform": _escape(source.source_platform)},
                        styles["source_note"],
                    )
                )
            if source.note:
                source_parts.append(Paragraph(_escape(source.note), styles["source_note"]))
            story.append(KeepTogether(source_parts))

    tags = list(post.tags.all())
    if tags:
        story.append(
            KeepTogether(
                [
                    Paragraph(_("Tags"), styles["section"]),
                    Paragraph(
                        "  ".join(f"#{_escape(tag.name)}" for tag in tags),
                        styles["tags"],
                    ),
                ]
            )
        )

    canonical_url = _escape(canonical_url)
    story.extend(
        [
            Spacer(1, 0.7 * cm),
            HRFlowable(
                width="100%",
                thickness=0.5,
                color=colors.HexColor("#cccccc"),
                spaceAfter=6,
            ),
            Paragraph(
                f'Anbloq - <link href="{canonical_url}" color="#55565a">'
                f"{canonical_url}</link>",
                styles["footer"],
            ),
        ]
    )

    doc.build(story, onFirstPage=_page_footer, onLaterPages=_page_footer)
    return buffer.getvalue()
