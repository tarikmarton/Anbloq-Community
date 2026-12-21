import json
from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.test import RequestFactory, SimpleTestCase, override_settings

from discussions.editor_media import media_kind
from discussions.forms import PostForm
from discussions.templatetags.post_formatting import post_excerpt, post_format
from discussions.views.editor import editor_media_config

EMOTE = 'https://cdn.7tv.app/emote/01FGH8NE3800064MEQW00DNBNG/2x.webp'
GIF = 'https://media2.giphy.com/media/v1.Y2lkPTQ/good123/giphy.gif?cid=abc&ep=v1&ct=g'


class EmbeddedMediaTests(SimpleTestCase):
    def test_exact_supported_https_hosts_and_paths(self):
        self.assertEqual(media_kind(EMOTE), 'emote')
        self.assertEqual(media_kind(GIF), 'gif')
        self.assertEqual(media_kind('https://cdn.7tv.app/emote/60ae7316f7c927fad14e6ca2/1x.webp'), 'emote')
        for url in ['https://evil.test/x.gif', 'https://media.giphy.com.evil.test/x.gif',
                    'https://media.giphy.com@evil.test/x.gif', 'http://media.giphy.com/media/id/giphy.gif',
                    'https://media.giphy.com:443/media/id/giphy.gif', 'data:image/svg+xml,bad',
                    'https://cdn.7tv.app/emote/id/2x.svg', EMOTE+'#fragment', GIF+'(bad)',
                    'https://media.giphy.com/media/../bad.gif']:
            with self.subTest(url=url):
                self.assertIsNone(media_kind(url))

    def test_inline_emotes_have_escaped_labels_and_remain_inline(self):
        html = post_format(f'Before ![PETPET "onerror="bad]({EMOTE}) after')
        self.assertIn('<p>Before <img class="post-emote"', html)
        self.assertIn('width="32" height="32"', html)
        self.assertIn('alt="PETPET &quot;onerror=&quot;bad"', html)
        self.assertIn(' after</p>', html)
        self.assertNotIn('"onerror=', html)

    def test_gifs_keep_provider_urls_and_attribution(self):
        html = post_format(f'![Reaction]({GIF})')
        self.assertIn('class="post-gif"', html)
        self.assertIn('cid=abc&amp;ep=v1&amp;ct=g', html)
        self.assertIn('>GIPHY</a>', html)
        self.assertIn('loading="lazy"', html)
        self.assertIn('referrerpolicy="no-referrer"', html)

    def test_unsupported_images_stay_literal_text(self):
        for url in ['https://evil.test/track.gif', 'javascript:alert%281%29',
                    'data:image/svg+xml,bad', 'https://media.giphy.com/media/id/payload.svg']:
            html = post_format(f'![image]({url})')
            self.assertNotIn('<img', html)
            self.assertIn('![image]', html)

    def test_media_markers_in_code_are_never_embedded(self):
        for text in [f'`![emote]({EMOTE})`', f'```\n![emote]({EMOTE})\n```']:
            self.assertNotIn('<img', post_format(text))

    def test_feed_preview_shows_media_with_bounded_requests(self):
        text = f'![Reaction]({GIF})\n\n' * 4 + f'![Emote]({EMOTE}) ' * 10
        html = post_excerpt(text)
        self.assertEqual(html.count('class="post-gif"'), 3)
        self.assertEqual(html.count('class="post-emote"'), 6)
        self.assertNotIn('![', html)
        self.assertNotIn('(https://', html)

    def test_standalone_gifs_share_rows_across_blank_lines_or_on_one_line(self):
        for separator in [' ', '\n', '\n\n\n']:
            with self.subTest(separator=separator):
                content = separator.join(f'![Reaction {n}]({GIF})' for n in range(3))
                html = post_format(content)
                self.assertEqual(html.count('class="post-media-row"'), 1)
                self.assertEqual(html.count('class="post-gif"'), 3)
                self.assertLess(html.index('alt="Reaction 0"'), html.index('alt="Reaction 1"'))
                self.assertLess(html.index('alt="Reaction 1"'), html.index('alt="Reaction 2"'))

    def test_text_and_blocks_keep_media_groups_at_their_original_position(self):
        pair = f'![One]({GIF})\n\n![Two]({GIF})'
        for middle, marker in [('An explanation.', 'An explanation.'), ('# Heading', '<h2>Heading'),
                               ('> Quote', '<blockquote>Quote'), ('- Item', '<li>Item'),
                               ('```\ncode\n```', '<pre><code>code'), ('---', '<hr>')]:
            with self.subTest(middle=middle):
                html = post_format(f'Before.\n\n{pair}\n\n{middle}\n\n{pair}\n\nAfter.')
                self.assertEqual(html.count('class="post-media-row"'), 2)
                self.assertLess(html.index('Before.'), html.index('class="post-media-row"'))
                self.assertLess(html.index('class="post-media-row"'), html.index(marker))
                self.assertLess(html.index(marker), html.rindex('class="post-media-row"'))
                self.assertLess(html.rindex('class="post-media-row"'), html.index('After.'))
                self.assertIn('</div>\n', html)

    def test_media_in_prose_code_and_untrusted_urls_are_not_grouped(self):
        for text in [f'Before ![One]({GIF}) after ![Two]({GIF})',
                     f'`![One]({GIF})`\n\n![Two]({GIF})',
                     f'```\n![One]({GIF})\n![Two]({GIF})\n```',
                     f'![Bad](https://evil.test/track.gif)\n\n![Two]({GIF})']:
            with self.subTest(text=text):
                self.assertNotIn('class="post-media-row"', post_format(text))

    def test_pending_uploads_share_the_same_safe_layout_in_editor_preview(self):
        html = post_format('![<script>](upload:new-1)\n\n![](upload:new-2)')
        self.assertIn('class="post-media-row"', html)
        self.assertEqual(html.count('data-inline-upload='), 2)
        self.assertNotIn('<script>', html)

    def test_feed_preview_is_short_and_escaped(self):
        short_preview = post_excerpt('word ' * 50 + '<script>bad</script>')
        self.assertEqual(short_preview.count('word'), 50)
        self.assertNotIn('…', short_preview)
        self.assertIn('&lt;script&gt;bad&lt;/script&gt;', short_preview)

        long_preview = post_excerpt('word ' * 70)
        self.assertEqual(long_preview.count('word'), 60)
        self.assertIn('word…</p>', long_preview)
        self.assertNotIn('<img', post_excerpt('![bad](https://evil.test/track.gif)'))

    def test_post_emotes_do_not_use_the_external_link_spam_budget(self):
        text = 'A reaction to the discussion. ' + f'![PETPET]({EMOTE}) ' * 7
        form = PostForm()
        form.cleaned_data = {'content': text}
        self.assertEqual(form.clean_content(), text.strip())

    def test_external_links_and_untrusted_media_keep_the_spam_limit(self):
        for text in ['https://example.com/source ' * 7, '![bad](https://evil.test/track.gif) ' * 7]:
            form = PostForm()
            form.cleaned_data = {'content': text}
            with self.subTest(text=text), self.assertRaises(ValidationError):
                form.clean_content()


@override_settings(ROOT_URLCONF='discussions.urls', LOGIN_URL='/accounts/login/', ALLOWED_HOSTS=['testserver'])
class EditorMediaConfigTests(SimpleTestCase):
    def request(self, method='get'):
        request = getattr(RequestFactory(), method)('/blogs/editor/media-config/')
        request.user = SimpleNamespace(is_authenticated=True)
        return request

    @override_settings(GIPHY_API_KEY='public-web-key', ANBLOQ_7TV_EMOTE_SET='global')
    def test_browser_configuration_has_only_provider_settings_and_no_cache(self):
        response = editor_media_config(self.request())
        self.assertEqual(json.loads(response.content), {'giphy_key': 'public-web-key', 'emote_set': 'global'})
        self.assertIn('no-store', response['Cache-Control'])

    @override_settings(GIPHY_API_KEY='', ANBLOQ_7TV_EMOTE_SET='https://evil.test/')
    def test_missing_key_and_invalid_emote_set_fall_back_cleanly(self):
        self.assertEqual(json.loads(editor_media_config(self.request()).content), {'giphy_key': '', 'emote_set': 'global'})

    @override_settings(ANBLOQ_7TV_EMOTE_SET='01FGH8NE3800064MEQW00DNBNG')
    def test_custom_community_emote_set(self):
        self.assertEqual(json.loads(editor_media_config(self.request()).content)['emote_set'], '01FGH8NE3800064MEQW00DNBNG')

    def test_anonymous_users_cannot_fetch_configuration(self):
        request = self.request()
        request.user = AnonymousUser()
        self.assertEqual(editor_media_config(request).status_code, 302)

    def test_configuration_is_read_only(self):
        self.assertEqual(editor_media_config(self.request('post')).status_code, 405)
