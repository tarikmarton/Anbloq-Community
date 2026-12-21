"""Bounded, cached delivery sizes for existing and new local image uploads."""

import hashlib
import os
import tempfile
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.conf import settings
from django.http import Http404
from PIL import Image, ImageOps, UnidentifiedImageError


IMAGE_WIDTHS = (32, 64, 128, 256, 320, 384, 640, 960)
RASTER_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp"}
CACHE_DIRECTORY = ".image-variants"


def image_width_url(url, width):
    """Only our local media handler understands resizing; never proxy remote URLs."""
    url = str(url or "")
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    media_url = settings.MEDIA_URL
    if (
        width not in IMAGE_WIDTHS
        or not media_url.startswith("/")
        or parts.scheme
        or parts.netloc
        or not parts.path.startswith(media_url)
        or Path(parts.path).suffix.lower() not in RASTER_EXTENSIONS
    ):
        return url
    query = [(key, value) for key, value in parse_qsl(parts.query) if key != "w"]
    query.append(("w", str(width)))
    return urlunsplit(parts._replace(query=urlencode(query)))


def resized_media_path(document_root, relative_path, width):
    """Return a WebP derivative after the caller has checked content access.

    The hidden cache is unreachable through the public media route. Source
    timestamps invalidate it, and fixed widths bound the work/cache per upload.
    Animation stays on the original file instead of becoming a still image.
    """
    try:
        width = int(width)
    except (TypeError, ValueError):
        raise Http404() from None
    if width not in IMAGE_WIDTHS:
        raise Http404()
    if not document_root or Path(relative_path).suffix.lower() not in RASTER_EXTENSIONS:
        return None

    root = Path(document_root).resolve()
    source = (root / relative_path).resolve()
    if not source.is_relative_to(root):
        raise Http404()

    temporary_path = None
    try:
        source_stat = source.stat()
        fingerprint = hashlib.sha256(
            f"v1:{relative_path}:{source_stat.st_mtime_ns}:{source_stat.st_size}:{width}".encode()
        ).hexdigest()
        target = root / CACHE_DIRECTORY / fingerprint[:2] / f"{fingerprint}.webp"
        if target.is_file():
            return target
        with Image.open(source) as image:
            if getattr(image, "n_frames", 1) > 1 or image.width * image.height > 40_000_000:
                return None
            image = ImageOps.exif_transpose(image)
            has_alpha = image.mode in {"RGBA", "LA"} or "transparency" in image.info
            image = image.convert("RGBA" if has_alpha else "RGB")
            if image.width > width:
                image = image.resize(
                    (width, max(1, round(image.height * width / image.width))),
                    Image.Resampling.LANCZOS,
                )
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".tmp", delete=False) as output:
                temporary_path = Path(output.name)
                image.save(output, format="WEBP", quality=80, method=6)
            os.replace(temporary_path, target)
        return target
    except (OSError, ValueError, Image.DecompressionBombError, UnidentifiedImageError):
        # Missing/invalid images retain the original handler's behavior. A
        # read-only cache must not break otherwise readable uploads either.
        return None
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
