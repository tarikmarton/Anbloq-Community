from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from .models import LibraryFile, LibraryFolder, LibraryShare
from .notes import MAX_NOTE_CHARACTERS, clean_note_name
from .services import clean_item_name, folder_descendants


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def clean(self, data, initial=None):
        files = data if isinstance(data, (list, tuple)) else [data]
        if not files or files == [None]:
            raise ValidationError(_("Choose one or more files to upload."))
        return [super().clean(file, initial) for file in files]


class UploadForm(forms.Form):
    files = MultipleFileField(
        label=_("Files"),
        widget=MultipleFileInput(attrs={"multiple": True}),
    )


class NoteForm(forms.Form):
    name = forms.CharField(
        label=_("Note name"),
        max_length=255,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )
    content = forms.CharField(
        label=_("Note text"),
        max_length=MAX_NOTE_CHARACTERS,
        required=False,
        strip=False,
        widget=forms.Textarea(attrs={"rows": 18, "dir": "auto"}),
    )
    revision = forms.CharField(widget=forms.HiddenInput, required=False, max_length=40)

    def clean_name(self):
        return clean_note_name(self.cleaned_data["name"])


class FolderForm(forms.Form):
    name = forms.CharField(
        label=_("Folder name"),
        max_length=180,
        widget=forms.TextInput(
            attrs={
                "placeholder": _("Untitled folder"),
                "autocomplete": "off",
            }
        ),
    )

    def __init__(self, *args, owner, parent=None, **kwargs):
        self.owner = owner
        self.parent = parent
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = clean_item_name(self.cleaned_data["name"], max_length=180)
        if LibraryFolder.objects.filter(
            owner=self.owner,
            parent=self.parent,
            name__iexact=name,
            trashed_at__isnull=True,
        ).exists():
            raise ValidationError(_("A folder with this name already exists here."))
        return name


class RenameForm(forms.Form):
    name = forms.CharField(label=_("New name"), max_length=255)

    def __init__(self, *args, item, **kwargs):
        self.item = item
        super().__init__(*args, **kwargs)
        self.fields["name"].max_length = 180 if isinstance(item, LibraryFolder) else 255

    def clean_name(self):
        if isinstance(self.item, LibraryFile) and self.item.is_note:
            return clean_note_name(self.cleaned_data["name"])
        max_length = 180 if isinstance(self.item, LibraryFolder) else 255
        name = clean_item_name(self.cleaned_data["name"], max_length=max_length)
        if (
            isinstance(self.item, LibraryFolder)
            and LibraryFolder.objects.filter(
                owner=self.item.owner,
                parent=self.item.parent,
                name__iexact=name,
                trashed_at__isnull=True,
            )
            .exclude(pk=self.item.pk)
            .exists()
        ):
            raise ValidationError(_("A folder with this name already exists here."))
        return name


class MoveForm(forms.Form):
    destination = forms.ModelChoiceField(
        label=_("Destination"),
        queryset=LibraryFolder.objects.none(),
        required=False,
        empty_label=_("My files"),
    )

    def __init__(self, *args, owner, item, **kwargs):
        super().__init__(*args, **kwargs)
        folders = LibraryFolder.objects.filter(
            owner=owner,
            trashed_at__isnull=True,
        ).order_by("name")
        if isinstance(item, LibraryFolder):
            invalid_ids = [
                folder.id for folder in folder_descendants(item, include_self=True)
            ]
            folders = folders.exclude(id__in=invalid_ids)
        self.fields["destination"].queryset = folders


class ShareForm(forms.Form):
    recipient = forms.CharField(
        label=_("Anbloq username"),
        max_length=150,
        required=False,
        widget=forms.TextInput(
            attrs={
                "placeholder": _("username"),
                "autocomplete": "off",
            }
        ),
    )
    permission = forms.ChoiceField(
        label=_("Permission"),
        choices=LibraryShare.Permission.choices,
    )
    create_link = forms.BooleanField(
        label=_("Create or update a share link"),
        required=False,
    )

    def __init__(self, *args, owner, **kwargs):
        self.owner = owner
        self.recipient_user = None
        super().__init__(*args, **kwargs)

    def clean_recipient(self):
        username = self.cleaned_data.get("recipient", "").strip()
        if not username:
            return ""
        user_model = get_user_model()
        try:
            self.recipient_user = user_model.objects.get(username__iexact=username)
        except user_model.DoesNotExist as exc:
            raise ValidationError(_("No Anbloq user has this username.")) from exc
        if self.recipient_user == self.owner:
            raise ValidationError(_("You already own this item."))
        return self.recipient_user.get_username()

    def clean(self):
        cleaned_data = super().clean()
        if not cleaned_data.get("recipient") and not cleaned_data.get("create_link"):
            raise ValidationError(_("Enter a username or create a share link."))
        return cleaned_data
