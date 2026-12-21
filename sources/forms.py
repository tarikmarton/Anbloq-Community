import re

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from discussions.models import Category, Tag

from .models import ExternalThread, SourceLibraryEntry


class SourceLibraryEntryForm(forms.ModelForm):
    class Meta:
        model = SourceLibraryEntry
        fields = ("url", "title", "note", "visibility")
        labels = {
            "url": _("Source link"),
            "title": _("Title"),
            "note": _("Note"),
            "visibility": _("Who can see this source?"),
        }
        help_texts = {
            "note": _("Optional context that helps you find or assess the source later."),
            "visibility": _(
                "Public sources appear in your profile library. Private sources are only visible to you."
            ),
        }
        widgets = {
            "url": forms.URLInput(
                attrs={
                    "placeholder": _("https://example.com/report"),
                    "inputmode": "url",
                    "autocomplete": "url",
                }
            ),
            "title": forms.TextInput(
                attrs={"placeholder": _("A clear name for this source")}
            ),
            "note": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": _("What is useful or important about this link?"),
                }
            ),
            "visibility": forms.RadioSelect,
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)

    def clean_url(self):
        url = self.cleaned_data["url"]
        if self.user is None:
            return url
        duplicate = SourceLibraryEntry.objects.filter(owner=self.user, url=url)
        if self.instance.pk:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if duplicate.exists():
            raise ValidationError(_("This link is already in your source library."))
        return url

    def clean_title(self):
        return self.cleaned_data["title"].strip()

    def clean_note(self):
        return self.cleaned_data.get("note", "").strip()


class ExternalThreadForm(forms.ModelForm):
    tags_text = forms.CharField(
        label=_("Tags"),
        required=False,
        help_text=_("Separate tags with commas. Example: EU, Geopolitics, Speedrunning"),
        widget=forms.TextInput(
            attrs={"placeholder": _("EU, Geopolitics, Speedrunning")}
        ),
    )

    class Meta:
        model = ExternalThread
        fields = (
            "source",
            "external_id",
            "author_handle",
            "source_url",
            "title",
            "short_excerpt",
            "published_at",
            "last_seen_at",
            "status",
            "license_note",
            "import_method",
            "category",
            "subcategory",
            "tags_text",
        )
        labels = {
            "source": _("External source"),
            "external_id": _("External ID"),
            "author_handle": _("Author handle"),
            "source_url": _("Original source URL"),
            "title": _("Source title"),
            "short_excerpt": _("Short excerpt"),
            "published_at": _("Published at"),
            "last_seen_at": _("Last seen at"),
            "status": _("Source status"),
            "license_note": _("License note"),
            "import_method": _("Import method"),
            "category": _("Main forum"),
            "subcategory": _("Subcategory"),
        }
        help_texts = {
            "external_id": _(
                "Optional platform ID. Use it for API imports or stable public IDs."
            ),
            "short_excerpt": _(
                "Keep this short. Do not copy full external posts unless the license clearly allows it."
            ),
            "license_note": _(
                "State the source rule or license, for example CC BY-SA or link-only reference."
            ),
        }
        widgets = {
            "title": forms.TextInput(
                attrs={"placeholder": _("External discussion title")}
            ),
            "source_url": forms.URLInput(attrs={"placeholder": _("https://...")}),
            "short_excerpt": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": _("Add a brief excerpt or neutral context."),
                }
            ),
            "published_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "last_seen_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["source"].queryset = self.fields["source"].queryset.filter(
            active=True
        )
        category_filter = Q(parent__isnull=True, is_active=True)
        subcategory_filter = Q(
            parent__isnull=False,
            is_active=True,
            parent__is_active=True,
        )
        if self.instance.pk:
            if self.instance.category_id:
                category_filter |= Q(pk=self.instance.category_id)
            if self.instance.subcategory_id:
                subcategory_filter |= Q(pk=self.instance.subcategory_id)
        self.fields["category"].queryset = Category.objects.filter(category_filter)
        self.fields["subcategory"].queryset = Category.objects.filter(
            subcategory_filter
        )
        self.fields["category"].required = False
        self.fields["subcategory"].required = False
        self.fields["subcategory"].empty_label = _("No subcategory")
        if self.instance.pk and not self.is_bound:
            self.initial["tags_text"] = ", ".join(
                self.instance.tags.values_list("name", flat=True)
            )

    def clean_short_excerpt(self):
        excerpt = self.cleaned_data.get("short_excerpt", "").strip()
        if len(excerpt) > 1200:
            raise ValidationError(_("Keep excerpts under 1,200 characters."))
        return excerpt

    def save(self, created_by=None, commit=True):
        thread = super().save(commit=False)
        if thread.source_id:
            thread.platform = thread.source.name
        if created_by is not None and not thread.created_by_id:
            thread.created_by = created_by
        if thread.subcategory and thread.subcategory.parent:
            thread.category = thread.subcategory.parent
        if commit:
            thread.save()
            thread.tags.set(self._parse_tags())
        return thread

    def _parse_tags(self):
        raw_tags = self.cleaned_data.get("tags_text", "")
        tag_names = []
        for value in re.split(r"[,\n]", raw_tags):
            name = value.strip().lstrip("#")
            if name and name.lower() not in [tag.lower() for tag in tag_names]:
                tag_names.append(name[:60])
        return [Tag.objects.get_or_create(name=name)[0] for name in tag_names]
