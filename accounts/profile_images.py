import io
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils.translation import gettext_lazy as _


PROFILE_IMAGE_MAX_BYTES = 8 * 1024 * 1024
PROFILE_IMAGE_MAX_PIXELS = 40_000_000
PROFILE_IMAGE_ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "AVIF", "BMP", "GIF"}
PROFILE_GIF_MAX_FRAMES = 200
PROFILE_GIF_MAX_TOTAL_PIXELS = 120_000_000
PROFILE_AVATAR_MAX_DIMENSION = 960
PROFILE_BANNER_MAX_WIDTH = 2400
PROFILE_BANNER_MAX_HEIGHT = 1200


def process_profile_image(uploaded_file, *, image_kind, allow_animated_gif=False):
    if uploaded_file.size > PROFILE_IMAGE_MAX_BYTES:
        raise ValidationError(
            _("%(name)s is larger than %(size)s MB.")
            % {
                "name": Path(uploaded_file.name).name,
                "size": PROFILE_IMAGE_MAX_BYTES // (1024 * 1024),
            }
        )

    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as candidate:
            image_format = candidate.format
            width, height = candidate.size
            frame_count = getattr(candidate, "n_frames", 1)
            candidate.verify()

        if image_format not in PROFILE_IMAGE_ALLOWED_FORMATS:
            raise ValidationError(_("Upload JPEG/JFIF, PNG, WebP, AVIF, BMP, or GIF images."))
        if not width or not height or width * height > PROFILE_IMAGE_MAX_PIXELS:
            raise ValidationError(
                _("%(name)s has too many pixels. Use an image below %(count)s megapixels.")
                % {
                    "name": Path(uploaded_file.name).name,
                    "count": PROFILE_IMAGE_MAX_PIXELS // 1_000_000,
                }
            )
        if image_format == "GIF":
            if not allow_animated_gif:
                raise ValidationError(
                    _("Choose a still image for this account.")
                )
            if (
                frame_count > PROFILE_GIF_MAX_FRAMES
                or width * height * frame_count > PROFILE_GIF_MAX_TOTAL_PIXELS
            ):
                raise ValidationError(
                    _(
                        "%(name)s is too complex. Use a GIF with up to %(count)s frames and smaller dimensions."
                    )
                    % {
                        "name": Path(uploaded_file.name).name,
                        "count": PROFILE_GIF_MAX_FRAMES,
                    }
                )

            uploaded_file.seek(0)
            return ContentFile(
                uploaded_file.read(),
                name=f"{Path(uploaded_file.name).stem[:80] or image_kind}.gif",
            )

        uploaded_file.seek(0)
        with Image.open(uploaded_file) as source:
            source.load()
            normalized = ImageOps.exif_transpose(source)
            has_alpha = (
                normalized.mode in {"RGBA", "LA"}
                or "transparency" in normalized.info
            )
            normalized = normalized.convert("RGBA" if has_alpha else "RGB")

        if image_kind == "avatar":
            normalized.thumbnail(
                (PROFILE_AVATAR_MAX_DIMENSION, PROFILE_AVATAR_MAX_DIMENSION),
                Image.Resampling.LANCZOS,
            )
        else:
            normalized.thumbnail(
                (PROFILE_BANNER_MAX_WIDTH, PROFILE_BANNER_MAX_HEIGHT),
                Image.Resampling.LANCZOS,
            )

        output = io.BytesIO()
        normalized.save(output, format="WEBP", quality=86, method=6)
    except ValidationError:
        raise
    except (
        Image.DecompressionBombError,
        UnidentifiedImageError,
        OSError,
        ValueError,
    ) as exc:
        raise ValidationError(
            _("%(name)s is not a readable image.")
            % {"name": Path(uploaded_file.name).name}
        ) from exc
    finally:
        uploaded_file.seek(0)

    generated_name = f"{Path(uploaded_file.name).stem[:80] or image_kind}.webp"
    return ContentFile(output.getvalue(), name=generated_name)
