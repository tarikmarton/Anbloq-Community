import io
from types import SimpleNamespace

from PIL import Image
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase, override_settings

from discussions.forms import CommentForm, PostForm, TraceForm
from discussions.inline_content import body_links, content_with_attachments, estimated_content_length, resolve_uploads, upload_keys
from discussions.models import Category
from discussions.templatetags.post_formatting import content_body, post_excerpt, post_format
from discussions.tests.test_image_delivery import temporary_media_root
from discussions.urls import urlpatterns as discussion_urls
from sources.models import SourceLibraryEntry
from sources.urls import urlpatterns as source_urls

urlpatterns = discussion_urls + source_urls
LOCAL_URL = '/media/posts/1/images/display/' + 'a' * 32 + '.webp'


def picture(name='photo.png', color='red'):
    data = io.BytesIO()
    Image.new('RGB', (90, 60), color).save(data, 'PNG')
    return SimpleUploadedFile(name, data.getvalue(), content_type='image/png')


class InlineContentTests(SimpleTestCase):
    def test_only_protected_upload_paths_can_be_images(self):
        self.assertIn('class="post-inline-image"', post_format(f'![Photo]({LOCAL_URL})'))
        for url in ['/media/profiles/1/private.webp', '/media/posts/1/../../private.webp',
                    'https://example.org/photo.webp', LOCAL_URL + '?extra=1', '//evil.org' + LOCAL_URL]:
            with self.subTest(url=url):
                self.assertNotIn('<img', post_format(f'![Photo]({url})'))

    def test_preview_pending_markers_are_escaped_and_code_stays_literal(self):
        rendered = post_format('![<script>](upload:new-1) `![](upload:new-2)`')
        self.assertIn('data-inline-upload="new-1"', rendered)
        self.assertIn('data-inline-alt="&lt;script&gt;"', rendered)
        self.assertNotIn('<script>', rendered)
        self.assertNotIn('data-inline-upload="new-2"', rendered)

    def test_resolution_and_source_derivation_ignore_code_examples(self):
        code = '`![](upload:new-2)`\n\n```md\n![](upload:new-3)\n[Example](https://example.org/code)\n```'
        text = f'![](upload:new-1)\n\n[Source](https://example.org/news)\n\n{code}'
        resolved = resolve_uploads(text, {'new-1': LOCAL_URL})
        self.assertIn(f'![]({LOCAL_URL})', resolved)
        self.assertIn(code, resolved)
        self.assertEqual(list(body_links(text)), [('https://example.org/news', 'Source')])
        self.assertEqual(estimated_content_length(code), len(code))

    def test_legacy_attachments_are_inside_body_once(self):
        image = SimpleNamespace(image=SimpleNamespace(url=LOCAL_URL), alt_text='Archive [photo]')
        source = SimpleNamespace(source_url='https://example.org/report', title='Report', note='Publication note')
        body = content_with_attachments('Existing discussion.', [image], [source])
        self.assertIn(f'![Archive (photo)]({LOCAL_URL})', body)
        self.assertIn('[Report](https://example.org/report)\n\nPublication note', body)
        self.assertEqual(content_with_attachments(body, [image], [source]), body)

    def test_upload_metadata_must_identify_each_file_once(self):
        for keys, count in [('new-1,new-1', 2), ('new-1', 2), ('other', 1), ('new-0', 1)]:
            data = {'inline_editor': '1', 'image_upload_keys': keys}
            with self.subTest(keys=keys), self.assertRaises(ValidationError):
                upload_keys(SimpleNamespace(has_text_editor=True, is_bound=True, data=data), count)

    def test_legacy_source_parentheses_are_encoded_and_do_not_duplicate(self):
        source = SimpleNamespace(source_url='https://example.org/wiki/Archive_(history)', title='History', note='')
        body = content_with_attachments('Discussion.', sources=[source])
        self.assertIn('href="https://example.org/wiki/Archive_%28history%29"', post_format(body))
        self.assertEqual(content_with_attachments(body, sources=[source]), body)


@override_settings(ROOT_URLCONF=__name__)
class InlineEditorSaveTests(TestCase):
    def setUp(self):
        self.media = self.settings(MEDIA_ROOT=temporary_media_root(self))
        self.media.enable()
        self.addCleanup(self.media.disable)
        self.user = User.objects.create_user(username='inline-author')
        self.category = Category.objects.create(name='Inline test forum', slug='inline-test-forum')

    def form(self, content, keys='', files=None, instance=None):
        data = QueryDict(mutable=True)
        data.update({'title': 'An archived discussion with inline references', 'category': str(self.category.pk),
                     'content': content, 'inline_editor': '1', 'image_upload_keys': keys})
        return PostForm(data=data, files={'images': files} if files else None, instance=instance, user=self.user)

    def save_post(self):
        form = self.form('Before the picture.\n\n![Archive photo](upload:new-1)\n\nAfter the picture.\n\n[Report](https://example.org/report)',
                         'new-1', [picture()])
        self.assertTrue(form.is_valid(), form.errors)
        return form.save(author=self.user)

    def test_post_persists_body_position_and_source_metadata(self):
        post = self.save_post()
        post.refresh_from_db()
        image = post.images.get()
        source = post.sources.get()
        self.assertEqual(source.title, 'Report')
        self.assertEqual(source.source_url, 'https://example.org/report')
        self.assertNotIn('upload:', post.content)
        self.assertIn(f'![Archive photo]({image.image.url})', post.content)
        rendered = content_body(post)
        self.assertLess(rendered.index('Before the picture.'), rendered.index('<img'))
        self.assertLess(rendered.index('<img'), rendered.index('After the picture.'))
        self.assertEqual(rendered.count('<img'), 1)
        self.assertIn('width="90" height="60"', rendered)
        self.assertNotIn('<img', post_excerpt(post.content))

    def test_editing_removes_inline_images_and_sources_without_resurrecting_them(self):
        post = self.save_post()
        initial = PostForm(instance=post, user=self.user).initial['content']
        self.assertEqual(initial, post.content)
        form = self.form('A revised discussion without the removed references.', instance=post)
        self.assertTrue(form.is_valid(), form.errors)
        post = form.save()
        self.assertFalse(post.images.exists())
        self.assertFalse(post.sources.exists())
        self.assertNotIn('<img', content_body(post))

    def test_legacy_edit_initial_contains_attachments_and_retains_them(self):
        post = self.save_post()
        post.content = 'The original discussion with separate attachments.'
        post.save(update_fields=['content'])
        body = PostForm(instance=post, user=self.user).initial['content']
        self.assertIn(post.images.get().image.url, body)
        self.assertIn('[Report](https://example.org/report)', body)
        form = self.form(body, instance=post)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.assertEqual(post.images.count(), 1)
        self.assertEqual(post.sources.count(), 1)

    def test_pending_reference_without_file_is_rejected(self):
        form = self.form('A discussion with an unrecognized ![](upload:new-7) upload.')
        self.assertFalse(form.is_valid())
        self.assertIn('images', form.errors)

    def test_uploaded_files_follow_text_order_and_unused_upload_is_discarded(self):
        form = self.form('First ![Blue](upload:new-2) then ![Red](upload:new-1).',
                         'new-1,new-2,new-3', [picture(), picture('blue.png', 'blue'), picture('unused.png')])
        self.assertTrue(form.is_valid(), form.errors)
        post = form.save(author=self.user)
        images = list(post.images.all())
        self.assertEqual([image.alt_text for image in images], ['Blue', 'Red'])
        self.assertLess(post.content.index(images[0].image.url), post.content.index(images[1].image.url))

    def test_final_url_length_is_checked_before_saving(self):
        form = self.form('A full discussion. ' + ' '.join(f'word{n}' for n in range(100)) + ' ![](upload:new-1)', 'new-1', [picture()])
        form.content_limit = len(form.data['content']) + 1
        self.assertFalse(form.is_valid())
        self.assertIn('content', form.errors)

    def test_comment_upload_is_rendered_at_its_body_position(self):
        post = self.save_post()
        data = QueryDict(mutable=True)
        data.update({'content': 'Before comment photo.\n\n![](upload:new-1)\n\nAfter comment photo.',
                     'inline_editor': '1', 'image_upload_keys': 'new-1', 'debate_label': 'addition'})
        form = CommentForm(data=data, files={'images': [picture()]}, user=self.user, post=post)
        self.assertTrue(form.is_valid(), form.errors)
        comment = form.save(commit=False)
        comment.post, comment.author = post, self.user
        comment.save()
        form.save_images(comment)
        comment.refresh_from_db()
        self.assertNotIn('upload:', comment.content)
        rendered = content_body(comment)
        self.assertEqual(rendered.count('<img'), 1)
        self.assertLess(rendered.index('<img'), rendered.index('After comment photo.'))

    def test_editor_places_attachment_controls_inside_body_component(self):
        html = render_to_string('discussions/components/form_fields.html', {'form': PostForm(user=self.user)})
        self.assertEqual(html.count('data-image-uploader'), 1)
        self.assertEqual(html.count('data-source-editor'), 1)
        self.assertIn('data-inline-assets hidden', html)
        self.assertIn('name="inline_editor"', html)
        self.assertIn('name="image_upload_keys"', html)
        self.assertIn('data-editor-source-panel', html)
        trace = TraceForm(user=self.user)
        self.assertFalse(trace.has_text_editor)
        self.assertNotIn('data-inline-assets', render_to_string('discussions/components/form_fields.html', {'form': trace}))

    def test_sources_only_match_the_current_users_library(self):
        other = User.objects.create_user(username='other-library-owner')
        SourceLibraryEntry.objects.create(owner=other, title='Private entry', url='https://example.org/report')
        post = self.save_post()
        self.assertIsNone(post.sources.get().library_entry_id)
