from django import forms
from django.conf import settings
from django.utils.translation import gettext_lazy as _

from .content import clean_article_html, text_content


class ArticleForm(forms.Form):
    title = forms.CharField(label=_("Title"), max_length=140)
    topic = forms.CharField(label=_("Topic"), max_length=80, required=False)
    language = forms.ChoiceField(label=_("Language"), choices=settings.LANGUAGES)
    summary = forms.CharField(
        label=_("Summary"),
        max_length=2000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text=_("Introduce the subject in a few sentences."),
    )
    content_html = forms.CharField(
        label=_("Article content"),
        max_length=200000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 20, "data-article-source": ""}),
    )
    edit_summary = forms.CharField(
        label=_("Change summary"), max_length=300, required=False
    )
    revision_token = forms.CharField(widget=forms.HiddenInput, required=False)

    def __init__(self, *args, submitting=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.submitting = submitting
        self.fields["title"].required = submitting

    def clean_content_html(self):
        content = clean_article_html(self.cleaned_data["content_html"])
        if self.submitting and len(text_content(content).strip()) < 80:
            raise forms.ValidationError(
                _("Write at least 80 characters before submitting your article.")
            )
        return content

    def clean_summary(self):
        summary = self.cleaned_data["summary"].strip()
        if self.submitting and not summary:
            raise forms.ValidationError(
                _("Add a summary before submitting your article.")
            )
        return summary


class ReviewForm(forms.Form):
    decision = forms.ChoiceField(
        choices=[
            ("approve", _("Approve article")),
            ("return", _("Request changes")),
        ]
    )
    note = forms.CharField(
        label=_("Review note"),
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 4}),
    )

    def clean(self):
        data = super().clean()
        if data.get("decision") == "return" and not data.get("note", "").strip():
            self.add_error(
                "note",
                _("Explain what needs to change before this article can be approved."),
            )
        return data
