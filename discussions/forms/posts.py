import re
from urllib.parse import urlparse

from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from billing.entitlements import user_has_premium
from sources.models import SourceLibraryEntry

from ..models import (
    Category,
    Comment,
    CommentImage,
    Post,
    PostImage,
    PostSource,
    Tag,
)
from ..hashtags import TAG_NAME_MAX_LENGTH, extract_hashtags
from ..inline_content import (
    body_links, content_with_attachments, estimated_content_length,
    inline_enabled, inline_image_plan, markup_url, resolve_uploads, upload_keys,
)
from ..post_images import (
    POST_IMAGE_MAX_BYTES,
    POST_IMAGE_MAX_COUNT,
    POST_IMAGE_TOTAL_BYTES,
    process_post_image,
)
from .common import (
    FREE_COMMENT_LIMIT,
    FREE_POST_LIMIT,
    PREMIUM_COMMENT_LIMIT,
    PREMIUM_POST_LIMIT,
    MultipleFileField,
    MultipleFileInput,
    SpamTrapMixin,
    configure_forum_choices,
    source_platform_from_url,
    validate_spam_text,
)


class SubcategorySelect(forms.Select):
    def create_option(
        self,
        name,
        value,
        label,
        selected,
        index,
        subindex=None,
        attrs=None,
    ):
        option = super().create_option(
            name,
            value,
            label,
            selected,
            index,
            subindex=subindex,
            attrs=attrs,
        )
        category = getattr(value, "instance", None)
        if category and category.parent_id:
            option["attrs"]["data-parent-id"] = str(category.parent_id)
        return option


class PostForm(SpamTrapMixin, forms.ModelForm):
    has_text_editor = True
    link_preview_exclusions = forms.JSONField(required=False, widget=forms.HiddenInput)
    inline_editor = forms.BooleanField(required=False, widget=forms.HiddenInput)
    image_upload_keys = forms.CharField(required=False, widget=forms.HiddenInput)
    tags_text = forms.CharField(
        label=_("Tags"),
        required=False,
        help_text=_(
            "Separate tags with commas. Hashtags like #EU in the blog text are added automatically."
        ),
        widget=forms.TextInput(
            attrs={"placeholder": _("EU, Geopolitics, Speedrunning")}
        ),
    )
    library_sources = forms.ModelMultipleChoiceField(
        label=_("Sources from your library"),
        required=False,
        queryset=SourceLibraryEntry.objects.none(),
        help_text=_(
            "Select saved links to attach. You can add or manage links in your source library."
        ),
        widget=forms.CheckboxSelectMultiple,
    )
    sources_text = forms.CharField(
        label=_("Sources"),
        required=False,
        help_text=_(
            "One link per line. Add an optional title after |, or insert a saved source below."
        ),
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "dir": "auto",
                "placeholder": _("https://example.com/source | Source title"),
            },
        ),
    )
    images = MultipleFileField(
        label=_("Images"),
        required=False,
        widget=MultipleFileInput(
            attrs={
                "accept": "image/jpeg,image/png,image/webp,image/gif,.jpg,.jpeg,.png,.webp,.gif",
                "class": "post-image-picker__input",
            }
        ),
    )

    class Meta:
        model = Post
        fields = (
            "title",
            "category",
            "subcategory",
            "content",
            "show_link_previews",
            "images",
            "library_sources",
            "sources_text",
            "tags_text",
        )
        labels = {
            "title": _("Title"),
            "category": _("Main forum"),
            "subcategory": _("Subcategory"),
            "content": _("Blog content"),
        }
        widgets = {
            "title": forms.TextInput(
                attrs={"placeholder": _("Write a specific, debate-ready title")}
            ),
            "content": forms.Textarea(
                attrs={
                    "class": "post-composer__textarea",
                    "rows": 14,
                    "dir": "auto",
                    "placeholder": _(
                        "Add context, claims, evidence, and the discussion angle."
                    ),
                }
            ),
            "subcategory": SubcategorySelect,
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        self.content_limit = (
            PREMIUM_POST_LIMIT if user_has_premium(self.user) else FREE_POST_LIMIT
        )
        forum = self.initial.get("category")
        self.knowledge_category = (
            forum if not self.instance.pk and isinstance(forum, Category) and hasattr(forum, "knowledge_forum")
            else None
        )
        if self.knowledge_category:
            # A discussion started in Knowledge belongs to that specific forum.
            self.fields["category"].queryset = Category.objects.filter(pk=forum.pk, is_active=True)
            self.fields["category"].widget = forms.HiddenInput()
            del self.fields["subcategory"]
        else:
            configure_forum_choices(self)
            self.fields["subcategory"].label_from_instance = lambda category: category.localized_name
            self.fields["subcategory"].required = False
            self.fields["subcategory"].empty_label = _("No subcategory")
        if self.user and getattr(self.user, "is_authenticated", False):
            self.fields["library_sources"].queryset = (
                SourceLibraryEntry.objects.filter(owner=self.user)
                .order_by("site_name", "title")
            )
        self.fields["content"].help_text = _("Text limit: %(count)s characters.") % {
            "count": f"{self.content_limit:,}"
        }
        self.fields["content"].widget.attrs["maxlength"] = str(self.content_limit)
        self.image_max_count = POST_IMAGE_MAX_COUNT
        self.image_max_bytes = POST_IMAGE_MAX_BYTES
        self.image_total_bytes = POST_IMAGE_TOTAL_BYTES
        self.image_max_size_mb = POST_IMAGE_MAX_BYTES // (1024 * 1024)
        self.image_total_size_mb = POST_IMAGE_TOTAL_BYTES // (1024 * 1024)
        self.fields["images"].help_text = _(
            "Add up to %(count)s JPEG, PNG, WebP, or GIF images. Each image can be up to %(size)s MB."
        ) % {"count": self.image_max_count, "size": self.image_max_size_mb}
        self.existing_images = (
            list(self.instance.images.all()) if self.instance.pk else []
        )
        pending_removed_ids = (
            set(self.data.getlist("remove_image_ids")) if self.is_bound else set()
        )
        if self.is_bound:
            self.image_order_value = ",".join(
                token
                for token in self.data.get("image_order", "").split(",")
                if token and token != "new"
            )
        else:
            self.image_order_value = ",".join(
                f"existing:{image.pk}" for image in self.existing_images
            )
        for post_image in self.existing_images:
            post_image.pending_alt_text = (
                self.data.get(f"image_alt_{post_image.pk}", post_image.alt_text)
                if self.is_bound
                else post_image.alt_text
            )
            post_image.pending_remove = str(post_image.pk) in pending_removed_ids
        if self.instance.pk and not self.is_bound:
            self.initial['link_preview_exclusions'] = self.instance.link_preview_exclusions
            if self.has_text_editor:
                self.initial['content'] = content_with_attachments(self.instance.content, self.existing_images, self.instance.sources.all())
            self.initial["tags_text"] = ", ".join(
                self.instance.tags.values_list("name", flat=True)
            )
            self.initial["sources_text"] = "\n".join(
                self._format_source_initial(source)
                for source in self.instance.sources.all()
            )

    def clean_content(self):
        content = self.cleaned_data["content"].strip()
        if len(content) > self.content_limit:
            raise ValidationError(
                _("Use at most %(count)s characters.") % {"count": self.content_limit}
            )
        return validate_spam_text(content, allow_emotes=True)

    def clean_subcategory(self):
        subcategory = self.cleaned_data.get("subcategory")
        category = self.cleaned_data.get("category")
        if subcategory and category and subcategory.parent_id != category.pk:
            raise ValidationError(
                _("Choose a subcategory from the selected main forum.")
            )
        return subcategory

    def clean_link_preview_exclusions(self):
        from ..templatetags.post_formatting import content_links
        value = self.cleaned_data.get('link_preview_exclusions')
        if value is None:
            value = []
        if not isinstance(value, list) or any(not isinstance(url, str) for url in value):
            raise ValidationError(_("The link preview settings could not be read. Try again."))
        return [url for url in content_links(self.cleaned_data.get('content', '')) if url in value]

    def clean_images(self):
        uploads = self.cleaned_data.get("images", [])
        keys = upload_keys(self, len(uploads))
        if len(uploads) > POST_IMAGE_MAX_COUNT:
            raise ValidationError(
                _("A blog can contain up to %(count)s images.")
                % {"count": POST_IMAGE_MAX_COUNT}
            )
        total_size = sum(upload.size for upload in uploads)
        if total_size > POST_IMAGE_TOTAL_BYTES:
            raise ValidationError(
                _("Keep the combined image upload below %(size)s MB.")
                % {"size": self.image_total_size_mb}
            )

        processed_images = []
        errors = []
        for index, upload in enumerate(uploads):
            try:
                image = process_post_image(upload)
                if keys:
                    image.upload_key = keys[index]
                processed_images.append(image)
            except ValidationError as exc:
                errors.extend(exc.error_list)
        if errors:
            raise ValidationError(errors)
        return processed_images

    def clean_sources_text(self):
        raw_sources = self.cleaned_data.get("sources_text", "")
        parsed_sources = []
        seen_urls = set()
        library_by_url = {(markup_url(entry.url) if inline_enabled(self) else entry.url): entry
                          for entry in self.fields["library_sources"].queryset}

        if inline_enabled(self):
            candidates = body_links(self.cleaned_data.get('content', ''))
        else:
            candidates = (self._parse_source_line(line.strip()) for line in raw_sources.splitlines() if line.strip())
        for source_url, title in candidates:
            try:
                source_url = forms.URLField().clean(source_url)
            except ValidationError:
                if inline_enabled(self):
                    continue
                raise
            if inline_enabled(self) and len(source_url) > PostSource._meta.get_field('source_url').max_length:
                continue
            if not title:
                title = urlparse(source_url).netloc
            if source_url in seen_urls:
                continue
            seen_urls.add(source_url)
            library_entry = library_by_url.get(source_url)
            parsed_sources.append(
                {
                    "source_url": source_url,
                    "title": title[:180],
                    "source_platform": source_platform_from_url(source_url),
                    "library_entry_id": library_entry.pk if library_entry else None,
                }
            )

        self.source_items = parsed_sources
        return raw_sources.strip()

    def clean(self):
        cleaned_data = super().clean()
        self._merge_library_sources(cleaned_data)
        self._clean_image_changes(cleaned_data)
        if inline_enabled(self) and estimated_content_length(cleaned_data.get('content', '')) > self.content_limit:
            self.add_error('content', _("Text limit reached."))
        return cleaned_data

    def _merge_library_sources(self, cleaned_data):
        selected_entries = cleaned_data.get("library_sources")
        if selected_entries is None:
            return

        source_items = []
        seen_urls = set()
        for entry in selected_entries:
            if entry.url in seen_urls:
                continue
            seen_urls.add(entry.url)
            source_items.append(
                {
                    "source_url": entry.url,
                    "title": entry.title,
                    "source_platform": entry.site_name,
                    "library_entry_id": entry.pk,
                }
            )

        for source in getattr(self, "source_items", []):
            if source["source_url"] in seen_urls:
                continue
            seen_urls.add(source["source_url"])
            source_items.append(source)
        self.source_items = source_items

    def _clean_image_changes(self, cleaned_data):
        if inline_enabled(self):
            try:
                self.image_plan, self.removed_image_ids, self.existing_image_alt_texts = inline_image_plan(
                    cleaned_data.get('content', ''), self.existing_images, cleaned_data.get('images', []), self.image_max_count,
                )
            except ValidationError as exc:
                self.add_error('images', exc)
            return
        existing_by_id = {image.pk: image for image in self.existing_images}
        removed_ids = set()
        for value in self.data.getlist("remove_image_ids") if self.is_bound else []:
            try:
                removed_ids.add(int(value))
            except (TypeError, ValueError):
                self.add_error(
                    None,
                    _(
                        "The image selection could not be read. Reload the page and try again."
                    ),
                )
                return

        if not removed_ids.issubset(existing_by_id):
            self.add_error(None, _("You can only remove images from this blog."))
            return

        processed_images = cleaned_data.get("images", [])
        kept_ids = [
            image.pk for image in self.existing_images if image.pk not in removed_ids
        ]
        if len(kept_ids) + len(processed_images) > POST_IMAGE_MAX_COUNT:
            self.add_error(
                "images",
                _("A blog can contain up to %(count)s images.")
                % {"count": POST_IMAGE_MAX_COUNT},
            )
            return

        existing_alt_texts = {}
        for image_id in kept_ids:
            alt_text = self.data.get(
                f"image_alt_{image_id}", existing_by_id[image_id].alt_text
            ).strip()
            if len(alt_text) > 300:
                self.add_error(
                    "images", _("Alternative text can contain up to 300 characters.")
                )
                return
            existing_alt_texts[image_id] = alt_text

        submitted_alt_texts = (
            self.data.getlist("image_alt_texts") if self.is_bound else []
        )
        for index, processed_image in enumerate(processed_images):
            alt_text = (
                submitted_alt_texts[index].strip()
                if index < len(submitted_alt_texts)
                else ""
            )
            if len(alt_text) > 300:
                self.add_error(
                    "images", _("Alternative text can contain up to 300 characters.")
                )
                return
            processed_image.alt_text = alt_text

        order_tokens = [
            token.strip()
            for token in (
                self.data.get("image_order", "") if self.is_bound else ""
            ).split(",")
            if token.strip()
        ]
        image_plan = []
        ordered_existing_ids = []
        new_placeholder_count = 0
        for token in order_tokens:
            if token == "new":
                new_placeholder_count += 1
                image_plan.append(("new", None))
                continue
            if not token.startswith("existing:"):
                self.add_error(
                    None,
                    _(
                        "The image order could not be read. Reload the page and try again."
                    ),
                )
                return
            try:
                image_id = int(token.removeprefix("existing:"))
            except ValueError:
                self.add_error(
                    None,
                    _(
                        "The image order could not be read. Reload the page and try again."
                    ),
                )
                return
            if image_id not in kept_ids or image_id in ordered_existing_ids:
                self.add_error(None, _("The image order contains an invalid image."))
                return
            ordered_existing_ids.append(image_id)
            image_plan.append(("existing", existing_by_id[image_id]))

        for image_id in kept_ids:
            if image_id not in ordered_existing_ids:
                image_plan.append(("existing", existing_by_id[image_id]))

        if new_placeholder_count not in {0, len(processed_images)}:
            self.add_error(
                None,
                _("The new image order could not be read. Select the images again."),
            )
            return
        if new_placeholder_count:
            processed_iterator = iter(processed_images)
            image_plan = [
                (kind, next(processed_iterator) if kind == "new" else item)
                for kind, item in image_plan
            ]
        else:
            image_plan.extend(("new", image) for image in processed_images)

        self.removed_image_ids = removed_ids
        self.existing_image_alt_texts = existing_alt_texts
        self.image_plan = image_plan

    def save(self, author=None, commit=True):
        post = super().save(commit=False)
        post.link_preview_exclusions = self.cleaned_data.get('link_preview_exclusions', [])
        is_edit = bool(post.pk)

        if author is not None:
            post.author = author
        elif not post.author_id:
            raise ValueError("PostForm.save() needs an author for new posts.")

        if post.subcategory and post.subcategory.parent:
            post.category = post.subcategory.parent

        if post.category_id and post.category.is_adult and not post.is_nsfw:
            post.is_nsfw = True
            post.nsfw_reason = post.nsfw_reason or "18+"

        if is_edit:
            post.edited = True

        if commit:
            post.save()
            post.tags.set(self._parse_tags())
            self.save_sources(post)
            self.save_images(post)

        return post

    def save_images(self, post):
        inline_urls = {}
        for post_image in self.existing_images:
            if post_image.pk in getattr(self, "removed_image_ids", set()):
                post_image.delete()

        for sort_order, (kind, item) in enumerate(getattr(self, "image_plan", [])):
            if kind == "existing":
                item.alt_text = self.existing_image_alt_texts[item.pk]
                item.sort_order = sort_order
                item.save(update_fields=["alt_text", "sort_order"])
                continue

            saved_image = PostImage.objects.create(
                post=post,
                image=item.image,
                thumbnail=item.thumbnail,
                alt_text=item.alt_text,
                original_name=item.original_name,
                width=item.width,
                height=item.height,
                file_size=item.file_size,
                sort_order=sort_order,
            )
            if inline_enabled(self):
                inline_urls[item.upload_key] = saved_image.image.url
        if inline_enabled(self):
            post.content = resolve_uploads(post.content, inline_urls)
            post.save(update_fields=['content'])

    def save_sources(self, post):
        post.sources.all().delete()
        sources = [
            PostSource(
                post=post,
                library_entry_id=source.get("library_entry_id"),
                title=source["title"],
                source_url=source["source_url"],
                source_platform=source["source_platform"],
                sort_order=index,
            )
            for index, source in enumerate(getattr(self, "source_items", []))
        ]
        if sources:
            PostSource.objects.bulk_create(sources)
        return sources

    def _parse_source_line(self, value):
        if "|" in value:
            url_part, title_part = value.split("|", 1)
            source_url = url_part.strip()
            title = title_part.strip()
        else:
            source_url = value
            title = ""

        if "." in source_url and "://" not in source_url:
            source_url = f"https://{source_url}"

        validator = forms.URLField()
        try:
            source_url = validator.clean(source_url)
        except ValidationError as exc:
            raise ValidationError(_("Enter one valid source URL per line.")) from exc

        if not title:
            parsed = urlparse(source_url)
            title = parsed.netloc.replace("www.", "")
        return source_url, title

    def _format_source_initial(self, source):
        if source.title:
            return f"{source.source_url} | {source.title}"
        return source.source_url

    def _parse_tags(self):
        raw_tags = self.cleaned_data.get("tags_text", "")
        candidates = [value.strip().lstrip("#") for value in re.split(r"[,\n]", raw_tags)]
        # Hashtags written directly in the blog text become tags as well.
        candidates += extract_hashtags(self.cleaned_data.get("content", ""))

        tag_names = []
        for value in candidates:
            name = value[:TAG_NAME_MAX_LENGTH]
            if name and name.lower() not in [tag.lower() for tag in tag_names]:
                tag_names.append(name)

        tags = []
        for name in tag_names:
            tag = Tag.objects.filter(name__iexact=name).first()
            if tag is None:
                tag = Tag.objects.create(name=name)
            tags.append(tag)

        return tags


class TraceForm(PostForm):
    """Media-first form for 24-hour traces.

    Traces reuse the existing post/image storage, but their forum metadata is kept
    out of the creation flow because it is not meaningful in a story tray.
    """

    TRACE_CONTENT_LIMIT = 1000
    has_text_editor = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.post_type = Post.PostType.TRACE
        for field_name in (
            "title",
            "category",
            "subcategory",
            "library_sources",
            "sources_text",
            "tags_text",
            "show_link_previews",
        ):
            self.fields[field_name].widget = forms.HiddenInput()

        self.fields["content"].required = False
        self.fields["content"].label = _("Caption")
        self.fields["content"].help_text = _(
            "Optional. Add up to %(count)s characters."
        ) % {"count": f"{self.TRACE_CONTENT_LIMIT:,}"}
        self.fields["content"].widget = forms.Textarea(
            attrs={
                "rows": 4,
                "maxlength": str(self.TRACE_CONTENT_LIMIT),
                "placeholder": _("Add a caption…"),
            }
        )
        self.fields["images"].label = _("Photos")
        self.fields["images"].help_text = _(
            "Choose 1–%(count)s photos. They will play as consecutive frames."
        ) % {"count": self.image_max_count}

    def clean_content(self):
        content = self.cleaned_data.get("content", "").strip()
        if len(content) > self.TRACE_CONTENT_LIMIT:
            raise ValidationError(
                _("A story can contain up to %(count)s characters.")
                % {"count": f"{self.TRACE_CONTENT_LIMIT:,}"}
            )
        return validate_spam_text(content)

    def clean_images(self):
        images = super().clean_images()
        if not images and not self.existing_images:
            raise ValidationError(_("Choose at least one photo for your story."))
        return images


class CommentForm(SpamTrapMixin, forms.ModelForm):
    has_text_editor = True
    is_comment_editor = True
    inline_editor = forms.BooleanField(required=False, widget=forms.HiddenInput)
    image_upload_keys = forms.CharField(required=False, widget=forms.HiddenInput)
    parent_comment_id = forms.IntegerField(required=False, widget=forms.HiddenInput)
    quoted_comment_id = forms.IntegerField(required=False, widget=forms.HiddenInput)
    quoted_text = forms.CharField(required=False, widget=forms.HiddenInput)
    images = MultipleFileField(
        label=_("Images and GIFs"), required=False,
        widget=MultipleFileInput(attrs={
            "accept": "image/jpeg,image/png,image/webp,image/gif,.jpg,.jpeg,.png,.webp,.gif",
            "class": "post-image-picker__input",
        }),
    )

    class Meta:
        model = Comment
        fields = ("content", "images")
        labels = {
            "content": _("Comment"),
        }
        widgets = {
            "content": forms.Textarea(
                attrs={
                    "rows": 5,
                    "class": "post-composer__textarea",
                    "dir": "auto",
                    "placeholder": _("Add a clear contribution to the discussion."),
                }
            ),
        }

    def clean_content(self):
        content = self.cleaned_data["content"].strip()
        limit = (
            PREMIUM_COMMENT_LIMIT
            if user_has_premium(getattr(self, "user", None))
            else FREE_COMMENT_LIMIT
        )
        if len(content) > limit:
            raise ValidationError(
                _("Use at most %(count)s characters.") % {"count": limit}
            )
        return validate_spam_text(content, allow_emotes=True)

    def clean_quoted_text(self):
        return self.cleaned_data.get("quoted_text", "").strip()[:500]

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user", None)
        self.post = kwargs.pop("post", None)
        super().__init__(*args, **kwargs)
        self.fields["content"].required = False
        self.image_max_count = 3
        self.image_max_bytes = POST_IMAGE_MAX_BYTES
        self.image_total_bytes = 20 * 1024 * 1024
        self.image_max_size_mb = self.image_max_bytes // (1024 * 1024)
        self.image_total_size_mb = 20
        self.fields["images"].help_text = _(
            "Add up to 3 images or GIFs, up to 10 MB each and 20 MB combined."
        )
        limit = (
            PREMIUM_COMMENT_LIMIT if user_has_premium(self.user) else FREE_COMMENT_LIMIT
        )
        self.fields["content"].help_text = _("Text limit: %(count)s characters.") % {
            "count": f"{limit:,}"
        }
        self.fields["content"].widget.attrs["maxlength"] = str(limit)

    def clean_parent_comment_id(self):
        parent_id = self.cleaned_data.get("parent_comment_id")
        self.parent_comment = None
        if parent_id:
            self.parent_comment = Comment.objects.filter(
                pk=parent_id, post=self.post, deleted=False,
            ).first()
            if self.parent_comment is None:
                raise ValidationError(_("The comment you are replying to is no longer available."))
        return parent_id

    def clean_images(self):
        uploads = self.cleaned_data.get("images", [])
        keys = upload_keys(self, len(uploads))
        if len(uploads) > self.image_max_count:
            raise ValidationError(_("A comment can contain up to 3 images or GIFs."))
        if sum(upload.size for upload in uploads) > self.image_total_bytes:
            raise ValidationError(_("Keep the combined image upload below 20 MB."))
        images = [process_post_image(upload) for upload in uploads]
        alt_texts = self.data.getlist("image_alt_texts")
        for index, image in enumerate(images):
            if keys:
                image.upload_key = keys[index]
            image.alt_text = alt_texts[index].strip() if index < len(alt_texts) else ""
            if len(image.alt_text) > 300:
                raise ValidationError(_("Alternative text can contain up to 300 characters."))
        return images

    def clean(self):
        cleaned = super().clean()
        if inline_enabled(self):
            try:
                plan, _removed, _alt_texts = inline_image_plan(
                    cleaned.get('content', ''), [], cleaned.get('images', []), self.image_max_count,
                )
                cleaned['images'] = [item for _kind, item in plan]
            except ValidationError as exc:
                self.add_error('images', exc)
            if estimated_content_length(cleaned.get('content', '')) > int(self.fields['content'].widget.attrs['maxlength']):
                self.add_error('content', _("Text limit reached."))
        if "content" in cleaned and "images" in cleaned:
            if len(cleaned["content"]) < 8 and not cleaned["images"]:
                self.add_error("content", _("Write a little more so your comment is useful to others."))
        return cleaned

    def save_images(self, comment):
        stored = []
        inline_urls = {}
        try:
            for index, image in enumerate(self.cleaned_data.get("images", [])):
                attachment = CommentImage(comment=comment, original_name=image.original_name,
                    alt_text=image.alt_text, width=image.width, height=image.height,
                    file_size=image.file_size, sort_order=index)
                stored.append(attachment)
                attachment.image.save(image.image.name, image.image, save=False)
                attachment.save()
                if inline_enabled(self):
                    inline_urls[image.upload_key] = attachment.image.url
            if inline_enabled(self):
                comment.content = resolve_uploads(comment.content, inline_urls)
                comment.save(update_fields=['content'])
        except Exception:
            for attachment in stored:
                if attachment.image:
                    attachment.image.delete(save=False)
            raise
