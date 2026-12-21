import io
import uuid
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from django import forms
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils.text import get_valid_filename
from django.utils.translation import gettext_lazy as _

from discussions.forms.common import (
    PREMIUM_UPLOAD_LIMIT,
)

from .models import PremiumNote, PremiumUpload

_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ZIP_MAGIC = b"PK\x03\x04"
_ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


class PremiumNoteForm(forms.ModelForm):
    body = forms.CharField(label=_("Note"), max_length=60000, widget=forms.Textarea(attrs={"rows": 8}))

    class Meta:
        model = PremiumNote
        fields = ("title", "body")
        labels = {
            "title": _("Title"),
            "body": _("Note"),
        }
        widgets = {
            "title": forms.TextInput(
                attrs={"placeholder": _("Source idea, draft, or private note")}
            ),
            "body": forms.Textarea(
                attrs={
                    "rows": 8,
                    "placeholder": _(
                        "Keep research notes, arguments, source lists, or drafts here."
                    ),
                }
            ),
        }


def _file_header(uploaded_file, length=16):
    uploaded_file.seek(0)
    header = uploaded_file.read(length)
    uploaded_file.seek(0)
    return header


def _sanitize_display_name(name):
    cleaned = get_valid_filename(Path(name or "").name)[:200].strip("._")
    return cleaned or "upload"


def _looks_like_markup(sample):
    text = sample.lstrip().lower()
    return (
        text.startswith("<!doctype html")
        or text.startswith("<html")
        or text.startswith("<?xml")
        or text.startswith("<svg")
        or text.startswith("<script")
    )


def _reencode_image(uploaded_file):
    uploaded_file.seek(0)
    with Image.open(uploaded_file) as source:
        source.load()
        if source.format not in _ALLOWED_IMAGE_FORMATS:
            raise ValidationError(_("Upload a JPEG, PNG, or WebP image."))
        normalized = ImageOps.exif_transpose(source)
        has_alpha = (
            normalized.mode in {"RGBA", "LA"}
            or "transparency" in normalized.info
        )
        normalized = normalized.convert("RGBA" if has_alpha else "RGB")

    output = io.BytesIO()
    normalized.save(output, format="WEBP", quality=86, method=6)
    uploaded_file.seek(0)

    display_stem = Path(_sanitize_display_name(uploaded_file.name)).stem[:80] or "image"
    stored = ContentFile(output.getvalue(), name=f"{uuid.uuid4().hex}.webp")
    stored.detected_content_type = "image/webp"
    stored.display_name = f"{display_stem}.webp"
    return stored


def _detect_document_type(uploaded_file):
    header = _file_header(uploaded_file, 8)
    extension = Path(uploaded_file.name or "").suffix.lower()

    if header.startswith(b"%PDF-"):
        return "application/pdf", ".pdf"
    if header.startswith(_OLE_MAGIC):
        if extension in {".xls", ".xlt"}:
            return "application/vnd.ms-excel", ".xls"
        return "application/msword", ".doc"
    if header.startswith(_ZIP_MAGIC):
        if extension == ".xlsx":
            return (
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ".xlsx",
            )
        if extension in {".docx", ".doc"}:
            return (
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ".docx",
            )
        raise ValidationError(
            _("Upload a PDF, image, text, CSV, Word, or Excel file.")
        )

    uploaded_file.seek(0)
    sample = uploaded_file.read(8192)
    uploaded_file.seek(0)
    try:
        text = sample.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError(
            _("Upload a PDF, image, text, CSV, Word, or Excel file.")
        ) from exc
    if _looks_like_markup(text):
        raise ValidationError(
            _("Upload a PDF, image, text, CSV, Word, or Excel file.")
        )
    if extension == ".csv":
        return "text/csv", ".csv"
    return "text/plain", ".txt"


class PremiumUploadForm(forms.ModelForm):
    class Meta:
        model = PremiumUpload
        fields = ("file",)
        labels = {"file": _("File")}
        help_texts = {
            "file": _("PDF, image, text, CSV, or office document. Limit: 25 MB.")
        }

    def clean_file(self):
        uploaded_file = self.cleaned_data["file"]
        if uploaded_file.size > PREMIUM_UPLOAD_LIMIT:
            raise ValidationError(_("Files can be up to 25 MB."))

        header = _file_header(uploaded_file, 16)
        is_image = (
            header.startswith(_JPEG_MAGIC)
            or header.startswith(_PNG_MAGIC)
            or (header.startswith(b"RIFF") and header[8:12] == b"WEBP")
        )
        try:
            if is_image:
                return _reencode_image(uploaded_file)
            mime_type, extension = _detect_document_type(uploaded_file)
        except ValidationError:
            raise
        except (
            Image.DecompressionBombError,
            UnidentifiedImageError,
            OSError,
            ValueError,
        ) as exc:
            raise ValidationError(
                _("Upload a PDF, image, text, CSV, Word, or Excel file.")
            ) from exc

        stored_name = f"{uuid.uuid4().hex}{extension}"
        uploaded_file.detected_content_type = mime_type
        uploaded_file.display_name = _sanitize_display_name(uploaded_file.name)
        uploaded_file.name = stored_name
        return uploaded_file
