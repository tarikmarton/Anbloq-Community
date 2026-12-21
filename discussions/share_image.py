"""1200x630 share images for blogs, used as og:image in link previews."""

from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.utils.translation import ngettext
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1200, 630
MARGIN = 96
TEXT_WIDTH = WIDTH - 2 * MARGIN

BACKGROUND = (3, 4, 5)
GRID = (24, 25, 28)
TEXT = (243, 245, 247)
SOFT = (168, 169, 173)
RULE = (44, 45, 48)
ACCENT = (255, 209, 0)

FONT_DIR = Path(__file__).resolve().parent / "share_fonts"
LOGO_PATH = Path(settings.BASE_DIR) / "discussions" / "static" / "discussions" / "img" / "icon.png"

# (font size, max lines) tried in order until the title fits.
TITLE_LAYOUTS = ((68, 3), (58, 4), (50, 5))


def _font(weight, size):
    return ImageFont.truetype(str(FONT_DIR / f"Inter-{weight}.ttf"), size)


def _wrap(draw, text, font, max_lines):
    """Greedy word wrap by pixel width; returns lines and whether text was cut."""
    lines, current = [], ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if draw.textlength(candidate, font=font) <= TEXT_WIDTH:
            current = candidate
            continue
        if current:
            lines.append(current)
        # A single word wider than the line is broken by characters.
        while draw.textlength(word, font=font) > TEXT_WIDTH:
            cut = len(word)
            while cut > 1 and draw.textlength(word[:cut], font=font) > TEXT_WIDTH:
                cut -= 1
            lines.append(word[:cut])
            word = word[cut:]
        current = word
    if current:
        lines.append(current)
    if len(lines) <= max_lines:
        return lines, False
    kept = lines[:max_lines]
    last = kept[-1]
    while last and draw.textlength(f"{last}…", font=font) > TEXT_WIDTH:
        last = last[:-1].rstrip()
    kept[-1] = f"{last}…"
    return kept, True


def _layout_title(draw, title):
    for size, max_lines in TITLE_LAYOUTS:
        font = _font("Bold", size)
        lines, cut = _wrap(draw, title, font, max_lines)
        if not cut or size == TITLE_LAYOUTS[-1][0]:
            return font, lines


def _meta_line(post):
    parts = [f"@{post.author.username}", post.created_at.strftime("%Y-%m-%d")]
    replies = post.visible_comment_count
    parts.append(ngettext("%(count)s reply", "%(count)s replies", replies) % {"count": replies})
    poll = getattr(post, "poll", None)
    if poll is not None:
        votes = poll.votes.count()
        parts.append(ngettext("Poll · %(count)s vote", "Poll · %(count)s votes", votes) % {"count": votes})
    return "   ·   ".join(parts)


def render_share_image(post):
    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(image)

    for x in range(0, WIDTH, 48):
        draw.line([(x, 0), (x, HEIGHT)], fill=GRID)
    for y in range(0, HEIGHT, 48):
        draw.line([(0, y), (WIDTH, y)], fill=GRID)
    draw.rectangle([0, 0, 11, HEIGHT], fill=ACCENT)

    logo = Image.open(LOGO_PATH).convert("RGBA").resize((52, 52), Image.LANCZOS)
    image.paste(logo, (MARGIN, 64), logo)
    draw.text((MARGIN + 68, 70), "Anbloq", font=_font("Bold", 34), fill=TEXT)

    forum = str(post.display_category.localized_name).upper()
    draw.text((MARGIN, 160), forum, font=_font("Bold", 24), fill=ACCENT)

    font, lines = _layout_title(draw, post.title)
    line_height = int(font.size * 1.18)
    y = 204
    for line in lines:
        draw.text((MARGIN, y), line, font=font, fill=TEXT)
        y += line_height

    draw.line([(MARGIN, 520), (WIDTH - MARGIN, 520)], fill=RULE, width=1)
    draw.text((MARGIN, 546), _meta_line(post), font=_font("Regular", 28), fill=SOFT)

    buffer = BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
