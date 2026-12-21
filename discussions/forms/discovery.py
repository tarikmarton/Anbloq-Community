from django import forms
from django.utils.translation import gettext_lazy as _

from ..models import (
    Category,
    Post,
)
from .common import (
    SORT_CHOICES,
)
from accounts.category_preferences import filter_categories


SEARCH_TABS = (
    ("all", _("All")),
    ("blogs", _("Blogs")),
    ("comments", _("Comments")),
    ("people", _("People")),
    ("topics", _("Tags & forums")),
    ("knowledge", _("Knowledge")),
    ("sources", _("Sources")),
)

SEARCH_SORT_CHOICES = (
    ("relevance", _("Most relevant")),
    ("newest", _("Newest first")),
    ("oldest", _("Oldest first")),
    ("active", _("Recently active")),
    ("discussed", _("Most discussed")),
)

SEARCH_PERIOD_CHOICES = (
    ("", _("Any time")),
    ("week", _("Past week")),
    ("month", _("Past month")),
    ("year", _("Past year")),
    ("older", _("Older than a year")),
)


class SearchForm(forms.Form):
    q = forms.CharField(
        label=_("Search"),
        required=False,
        max_length=200,
        widget=forms.SearchInput(
            attrs={
                "placeholder": _("Search blogs, comments, people, tags, or forums"),
                "autocomplete": "off",
                "enterkeyhint": "search",
                "spellcheck": "false",
            }
        ),
    )
    tab = forms.ChoiceField(required=False, choices=SEARCH_TABS, widget=forms.HiddenInput)
    forum = forms.ChoiceField(label=_("Forum"), required=False, choices=())
    type = forms.ChoiceField(label=_("Blog type"), required=False, choices=())
    period = forms.ChoiceField(
        label=_("Time"), required=False, choices=SEARCH_PERIOD_CHOICES
    )
    sort = forms.ChoiceField(
        label=_("Sort"), required=False, choices=SEARCH_SORT_CHOICES
    )

    def __init__(self, *args, request=None, **kwargs):
        super().__init__(*args, **kwargs)
        forums = Category.objects.filter(is_active=True).select_related("parent")
        forums = list(filter_categories(forums, request) if request is not None else forums)
        children = {}
        for category in forums:
            if category.parent_id:
                children.setdefault(category.parent_id, []).append(category)
        choices = [("", _("All forums"))]
        for parent in (category for category in forums if category.parent_id is None):
            group = [(parent.slug, _("All of %(forum)s") % {"forum": parent.localized_name})]
            group += [(child.slug, child.localized_name) for child in children.get(parent.pk, [])]
            choices.append((parent.localized_name, group))
        self.fields["forum"].choices = choices
        self.forums_by_slug = {category.slug: category for category in forums}
        self.fields["type"].choices = [("", _("All types"))] + [
            (value, label)
            for value, label in Post.PostType.choices
            if value != Post.PostType.TRACE
        ]

    def clean_tab(self):
        return self.cleaned_data.get("tab") or "all"

    def clean_sort(self):
        return self.cleaned_data.get("sort") or "relevance"

    def clean_forum(self):
        return self.forums_by_slug.get(self.cleaned_data.get("forum") or "")


class ArchiveFilterForm(forms.Form):
    q = forms.CharField(
        label=_("Search"),
        required=False,
        max_length=120,
        widget=forms.SearchInput(attrs={"placeholder": _("Search the archive")}),
    )
    category = forms.ModelChoiceField(
        label=_("Forum"),
        required=False,
        queryset=Category.objects.none(),
        empty_label=_("All forums"),
    )
    tag = forms.CharField(
        label=_("Tag"),
        required=False,
        max_length=80,
        widget=forms.TextInput(attrs={"placeholder": _("Cybersecurity")}),
    )
    sort = forms.ChoiceField(label=_("Sort"), choices=SORT_CHOICES, initial="newest")

    def __init__(self, *args, request=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.filter(
            parent__isnull=True,
            is_active=True,
        )
        if request is not None:
            self.fields["category"].queryset = filter_categories(self.fields["category"].queryset, request)

    def clean_tag(self):
        return self.cleaned_data["tag"].strip().lstrip("#")
