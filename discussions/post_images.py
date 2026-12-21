import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils.translation import gettext_lazy as _


POST_IMAGE_MAX_COUNT = getattr(settings, "ANBLOQ_POST_IMAGE_MAX_COUNT", 6)
POST_IMAGE_MAX_BYTES = getattr(settings, "ANBLOQ_POST_IMAGE_MAX_BYTES", 10 * 1024 * 1024)
POST_IMAGE_TOTAL_BYTES = getattr(settings, "ANBLOQ_POST_IMAGE_TOTAL_BYTES", 30 * 1024 * 1024)
POST_IMAGE_MAX_PIXELS = getattr(settings, "ANBLOQ_POST_IMAGE_MAX_PIXELS", 40_000_000)
POST_IMAGE_MAX_DIMENSION = getattr(settings, "ANBLOQ_POST_IMAGE_MAX_DIMENSION", 2400)
POST_IMAGE_THUMBNAIL_DIMENSION = getattr(settings, "ANBLOQ_POST_IMAGE_THUMBNAIL_DIMENSION", 960)
POST_IMAGE_ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}
GIF_MAX_FRAMES = 200
GIF_MAX_DECODED_PIXELS = 40_000_000


def _encode_gif(source):
    count = getattr(source, "n_frames", 1)
    if count > GIF_MAX_FRAMES or source.width * source.height * count > GIF_MAX_DECODED_PIXELS:
        raise ValidationError(_("This GIF is too complex. Use a smaller or shorter GIF."))
    frames, thumbnails, durations = [], [], []
    decoded_pixels = 0
    for index in range(count):
        source.seek(index)
        decoded_pixels += source.width * source.height
        if decoded_pixels > GIF_MAX_DECODED_PIXELS:
            raise ValidationError(_("This GIF is too complex. Use a smaller or shorter GIF."))
        frame = source.convert("RGBA")
        frame.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
        frames.append(frame)
        thumbnail = frame.copy()
        thumbnail.thumbnail((POST_IMAGE_THUMBNAIL_DIMENSION,) * 2, Image.Resampling.LANCZOS)
        thumbnails.append(thumbnail)
        durations.append(max(20, min(int(source.info.get("duration", 100)), 10000)))
    buffers = []
    for images in (frames, thumbnails):
        buffer = io.BytesIO()
        images[0].save(buffer, format="GIF", save_all=True, append_images=images[1:],
                       duration=durations, loop=0, disposal=2)
        if buffer.tell() > POST_IMAGE_MAX_BYTES:
            raise ValidationError(_("The processed GIF is too large. Use a smaller GIF."))
        buffers.append(buffer)
    return frames[0], *buffers


@dataclass
class ProcessedPostImage:
    image: ContentFile
    thumbnail: ContentFile
    original_name: str
    width: int
    height: int
    file_size: int
    alt_text: str = ""


def process_post_image(uploaded_file):
    if uploaded_file.size > POST_IMAGE_MAX_BYTES:
        raise ValidationError(
            _("%(name)s is larger than %(size)s MB.")
            % {
                "name": Path(uploaded_file.name).name,
                "size": POST_IMAGE_MAX_BYTES // (1024 * 1024),
            }
        )

    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as candidate:
            image_format = candidate.format
            width, height = candidate.size
            candidate.verify()

        if image_format not in POST_IMAGE_ALLOWED_FORMATS:
            raise ValidationError(_("Upload JPEG, PNG, WebP, or GIF images."))
        if not width or not height or width * height > POST_IMAGE_MAX_PIXELS:
            raise ValidationError(
                _("%(name)s has too many pixels. Use an image below %(count)s megapixels.")
                % {
                    "name": Path(uploaded_file.name).name,
                    "count": POST_IMAGE_MAX_PIXELS // 1_000_000,
                }
            )

        uploaded_file.seek(0)
        with Image.open(uploaded_file) as source:
            if image_format == "GIF":
                normalized, display_buffer, thumbnail_buffer = _encode_gif(source)
                return ProcessedPostImage(
                    image=ContentFile(display_buffer.getvalue(), name="image.gif"),
                    thumbnail=ContentFile(thumbnail_buffer.getvalue(), name="image.gif"),
                    original_name=Path(uploaded_file.name).name[:255],
                    width=normalized.width, height=normalized.height,
                    file_size=display_buffer.tell(),
                )
            source.load()
            normalized = ImageOps.exif_transpose(source)
            has_alpha = normalized.mode in {"RGBA", "LA"} or "transparency" in normalized.info
            normalized = normalized.convert("RGBA" if has_alpha else "RGB")

        normalized.thumbnail(
            (POST_IMAGE_MAX_DIMENSION, POST_IMAGE_MAX_DIMENSION),
            Image.Resampling.LANCZOS,
        )
        display_buffer = io.BytesIO()
        normalized.save(display_buffer, format="WEBP", quality=86, method=6)

        thumbnail = normalized.copy()
        thumbnail.thumbnail(
            (POST_IMAGE_THUMBNAIL_DIMENSION, POST_IMAGE_THUMBNAIL_DIMENSION),
            Image.Resampling.LANCZOS,
        )
        thumbnail_buffer = io.BytesIO()
        thumbnail.save(thumbnail_buffer, format="WEBP", quality=82, method=6)
    except ValidationError:
        raise
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, ValueError, EOFError, OverflowError) as exc:
        raise ValidationError(
            _("%(name)s is not a readable image.") % {"name": Path(uploaded_file.name).name}
        ) from exc
    finally:
        uploaded_file.seek(0)

    generated_name = f"{Path(uploaded_file.name).stem[:80] or 'image'}.webp"
    display_content = ContentFile(display_buffer.getvalue(), name=generated_name)
    thumbnail_content = ContentFile(thumbnail_buffer.getvalue(), name=generated_name)
    return ProcessedPostImage(
        image=display_content,
        thumbnail=thumbnail_content,
        original_name=Path(uploaded_file.name).name[:255],
        width=normalized.width,
        height=normalized.height,
        file_size=display_content.size,
    )
