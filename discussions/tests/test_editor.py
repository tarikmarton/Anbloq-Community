import json
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.middleware.csrf import CsrfViewMiddleware, get_token
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import path, resolve, reverse
from django.utils import translation
from django.utils.html import escape
from django.utils.safestring import mark_safe

from discussions.forms.common import FREE_COMMENT_LIMIT, FREE_POST_LIMIT, PREMIUM_COMMENT_LIMIT, PREMIUM_POST_LIMIT
from discussions.forms import CommentForm, PostForm
from discussions.templatetags.post_formatting import post_format
from discussions.views.editor import preview_post

urlpatterns = [path("blogs/editor/preview/", preview_post, name="preview_post")]


@override_settings(ROOT_URLCONF='discussions.urls')
class PostEditorTemplateTests(SimpleTestCase):
    def test_preview_route_keeps_existing_post_slugs_accessible(self):
        self.assertEqual(reverse('preview_post'), '/blogs/editor/preview/')
        self.assertEqual(resolve('/blogs/preview/').url_name, 'post_detail')

    def test_real_post_form_renders_localized_editor_and_plain_text_fallback(self):
        for language in ['en', 'de', 'es', 'fr', 'pt', 'ru', 'ar', 'hi']:
            with self.subTest(language=language), translation.override(language):
                form = PostForm(initial={'content': '<script>unsafe</script>'})
                html = render_to_string('discussions/components/post_editor.html', {'field': form['content']})
                self.assertIn('data-post-composer', html)
                self.assertIn('data-editor-toolbar', html)
                self.assertIn('data-editor-visual', html)
                self.assertNotIn('data-editor-mode=', html)
                self.assertIn(translation.gettext('Bulleted list'), html)
                self.assertIn(f'maxlength="{FREE_POST_LIMIT}"', html)
                self.assertIn('&lt;script&gt;unsafe&lt;/script&gt;', html)
                self.assertNotIn('<script>', html)
                self.assertNotIn('textarea hidden', html)

    def test_existing_post_content_is_rendered_for_the_visual_editor(self):
        form = PostForm(initial={'content': '# Archive\n\n**Context**\n\n<script>alert(1)</script>'})
        html = render_to_string('discussions/components/post_editor.html', {'field': form['content']})
        initial = html.split('<template data-editor-initial>', 1)[1].split('</template>', 1)[0]
        self.assertIn('<h2>Archive</h2>', initial)
        self.assertIn('<strong>Context</strong>', initial)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', initial)

    def test_comment_form_has_compact_media_editor_and_plain_text_fallback(self):
        for language in ['en', 'de', 'es', 'fr', 'pt', 'ru', 'ar', 'hi']:
            with self.subTest(language=language), translation.override(language):
                form = CommentForm()
                html = render_to_string('discussions/components/form_fields.html', {'form': form})
                self.assertIn('post-composer--comment', html)
                self.assertIn('data-editor-visual', html)
                self.assertIn('<template data-editor-initial>', html)
                self.assertNotIn('data-editor-mode=', html)
                self.assertNotIn('data-editor-preview', html)
                self.assertIn('data-editor-action="gif"', html)
                self.assertIn('data-editor-action="emote"', html)
                self.assertNotIn('data-editor-action="heading"', html)
                self.assertIn('data-media-search', html)
                self.assertIn('rows="5"', html)
                self.assertIn(f'maxlength="{FREE_COMMENT_LIMIT}"', html)
                self.assertNotIn('textarea hidden', html)

    def test_comment_emotes_validate_with_images_and_reply_fields_available(self):
        from django.http import QueryDict
        content = 'A reply with reactions. ' + '![PETPET](https://cdn.7tv.app/emote/01FSNK0GP000038GDBZ91HT6SQ/2x.webp) ' * 7
        data = QueryDict(mutable=True)
        data['content'] = content
        form = CommentForm(data=data)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['content'], content.strip())
        self.assertIn('images', form.fields)
        self.assertIn('parent_comment_id', form.fields)
        self.assertIn('quoted_comment_id', form.fields)


class PostFormattingTests(SimpleTestCase):
    def test_existing_formatting_and_html_escaping(self):
        rendered = post_format('# Archive heading\n\n**strong** and *context*\n\n- first\n- second\n\n> quote\n\n<script>alert(1)</script>')
        for expected in ['<h2>Archive heading</h2>', '<strong>strong</strong>', '<em>context</em>',
                         '<ul><li>first</li><li>second</li></ul>', '<blockquote>quote</blockquote>',
                         '&lt;script&gt;alert(1)&lt;/script&gt;']:
            self.assertIn(expected, rendered)
        self.assertNotIn('<script>', rendered)

    def test_links_and_nested_inline_formatting(self):
        rendered = post_format('[**Source**](https://example.com/a_%28b%29?q=1&lang=en) ~~old~~ ***both*** **bold *and italic***')
        self.assertIn('href="https://example.com/a_%28b%29?q=1&amp;lang=en"', rendered)
        self.assertIn('rel="nofollow ugc noopener noreferrer"', rendered)
        self.assertIn('<strong>Source</strong></a>', rendered)
        self.assertIn('<del>old</del>', rendered)
        self.assertIn('<strong><em>both</em></strong>', rendered)
        self.assertIn('<strong>bold <em>and italic</em></strong>', rendered)

    def test_ordered_lists_quotes_and_rules(self):
        self.assertEqual(post_format('1. one\n2. two\n\n> line 1\n> line 2\n\n---'),
                         '<ol><li>one</li><li>two</li></ol>\n<blockquote>line 1<br>line 2</blockquote>\n<hr>')

    def test_fenced_code_is_escaped_and_not_formatted(self):
        self.assertEqual(post_format('```python\nif a < b:\n  print("**raw**")\n```'),
                         '<pre><code class="language-python">if a &lt; b:\n  print(&quot;**raw**&quot;)</code></pre>')
        self.assertEqual(post_format('```\n<script>\n**raw**'), '<pre><code>&lt;script&gt;\n**raw**</code></pre>')
        self.assertIn('<code>**raw** &lt;img&gt;</code>', post_format('`**raw** <img>`'))

    def test_unsafe_links_never_become_anchors(self):
        for url in ['javascript:alert%281%29', 'data:text/html,test', 'javascript&#58;alert',
                    '&#106;avascript:alert', 'java&#10;script:alert', '//evil.test',
                    'https://user@evil.test/', 'https:\\evil.test', 'https://[invalid']:
            with self.subTest(url=url):
                self.assertNotIn('<a ', post_format(f'[click]({url})'))

    def test_raw_html_and_attribute_payloads_are_text(self):
        for text in ['<img src=x onerror=alert(1)>', '<svg/onload=alert(1)>',
                     '[<img src=x>](https://example.com/"onmouseover="bad)',
                     mark_safe('<script>unsafe</script>')]:
            rendered = post_format(text)
            self.assertNotIn('<img', rendered)
            self.assertNotIn('<svg', rendered)
            self.assertNotIn('<script', rendered)
            self.assertNotIn('"onmouseover=', rendered)

    def test_hashtags_link_only_in_text_not_code_or_existing_links(self):
        tag = SimpleNamespace(name='EU', get_absolute_url=lambda: '/tags/eu/')
        rendered = post_format('**#EU** `#EU` [#EU](https://example.com/)\n\n```\n#EU\n```', [tag])
        self.assertEqual(rendered.count('class="hashtag"'), 1)
        self.assertIn('<code>#EU</code>', rendered)
        self.assertIn('>#EU</a>', rendered)

    def test_long_unmatched_delimiters_and_brackets_remain_text(self):
        text = '[' * 12000 + '**' + 'a' * 12000 + '`' + 'b' * 12000 + '~~' + 'c' * 12000
        self.assertEqual(post_format(text), f'<p>{escape(text)}</p>')


@override_settings(ROOT_URLCONF=__name__, LOGIN_URL='/accounts/login/', ALLOWED_HOSTS=['testserver'])
class PostPreviewTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = SimpleNamespace(pk=7, is_authenticated=True)
        self.rate_limit = patch('discussions.views.editor.request_is_limited', return_value=False)
        self.limited = self.rate_limit.start()
        self.addCleanup(self.rate_limit.stop)
        self.premium_patch = patch('discussions.views.editor.user_has_premium', return_value=False)
        self.premium = self.premium_patch.start()
        self.addCleanup(self.premium_patch.stop)

    def request(self, content='', method='post', kind=None):
        data = {'content': content}
        if kind is not None:
            data['kind'] = kind
        request = getattr(self.factory, method)('/blogs/editor/preview/', data)
        request.user = self.user
        return request

    def test_requires_login(self):
        request = self.request('text')
        request.user = AnonymousUser()
        response = preview_post(request)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

    def test_requires_post(self):
        self.assertEqual(preview_post(self.request(method='get')).status_code, 405)

    def test_uses_published_renderer_and_disables_caching(self):
        text = '# Heading\n\n**bold**\n\n```\n<script>\n```'
        response = preview_post(self.request(text))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)['html'], post_format(text))
        self.assertIn('no-store', response['Cache-Control'])
        self.limited.assert_called_once()

    def test_free_and_premium_limits_match_post_form(self):
        self.assertEqual(preview_post(self.request('x' * FREE_POST_LIMIT)).status_code, 200)
        self.assertEqual(preview_post(self.request('x' * (FREE_POST_LIMIT + 1))).status_code, 400)
        self.premium.return_value = True
        self.assertEqual(preview_post(self.request('x' * PREMIUM_POST_LIMIT)).status_code, 200)
        self.assertEqual(preview_post(self.request('x' * (PREMIUM_POST_LIMIT + 1))).status_code, 400)

    def test_rate_limit_is_enforced(self):
        self.limited.return_value = True
        response = preview_post(self.request('text'))
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response['Retry-After'], '60')

    def test_comment_preview_matches_free_and_premium_comment_limits(self):
        self.assertEqual(preview_post(self.request('x' * FREE_COMMENT_LIMIT, kind='comment')).status_code, 200)
        self.assertEqual(preview_post(self.request('x' * (FREE_COMMENT_LIMIT + 1), kind='comment')).status_code, 400)
        self.premium.return_value = True
        self.assertEqual(preview_post(self.request('x' * PREMIUM_COMMENT_LIMIT, kind='comment')).status_code, 200)
        self.assertEqual(preview_post(self.request('x' * (PREMIUM_COMMENT_LIMIT + 1), kind='comment')).status_code, 400)

    def test_comment_preview_renders_emotes_and_gifs_with_shared_renderer(self):
        content = '![PETPET](https://cdn.7tv.app/emote/01FSNK0GP000038GDBZ91HT6SQ/2x.webp)\n\n![GIF](https://media2.giphy.com/media/WRQBXSCnEFJIuxktnw/200.webp)'
        response = preview_post(self.request(content, kind='comment'))
        self.assertEqual(json.loads(response.content)['html'], post_format(content))
        self.assertIn(b'post-emote', response.content)
        self.assertIn(b'post-gif', response.content)

    def test_unknown_editor_kinds_are_rejected(self):
        self.assertEqual(preview_post(self.request('text', kind='unknown')).status_code, 400)

    def test_csrf_protection_is_preserved(self):
        middleware = CsrfViewMiddleware(lambda request: None)
        request = self.request('text')
        self.assertEqual(middleware.process_view(request, preview_post, (), {}).status_code, 403)
        request = self.request('text')
        token = get_token(request)
        request.COOKIES['csrftoken'] = request.META['CSRF_COOKIE']
        request.META['HTTP_X_CSRFTOKEN'] = token
        self.assertIsNone(middleware.process_view(request, preview_post, (), {}))
