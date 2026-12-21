import json
import re
import socket
import time
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import translation

from discussions.forms import PostForm
from discussions.link_previews import MAX_BYTES, fetch_public, get_link_preview, public_target
from discussions.models import Category, Post
from discussions.templatetags.post_formatting import content_body, content_links, post_format, with_link_previews
from discussions.views.editor import editor_link_preview

URL = 'https://example.org/archive?a=1&b=2'
PUBLIC = [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', ('93.184.215.14', 443))]


class AutomaticLinkTests(SimpleTestCase):
    def test_plain_links_keep_query_strings_fragments_and_balanced_parentheses(self):
        text = f'Visit ({URL}), https://example.org/wiki/Archive_(history).\nwww.example.org/path#history'
        html = post_format(text)
        self.assertIn('href="https://example.org/archive?a=1&amp;b=2"', html)
        self.assertIn('href="https://example.org/wiki/Archive_(history)"', html)
        self.assertIn('href="https://www.example.org/path#history"', html)
        self.assertIn('</a>),', html)
        self.assertEqual(len(content_links(text)), 3)

    def test_deduplicates_links_without_linking_code_images_or_nested_labels(self):
        text = (f'{URL}\n[Archive]({URL})\n`https://code.example.org`\n'
                '```\nhttps://fenced.example.org\n```\n'
                '![GIF](https://media.giphy.com/media/archive123/giphy.gif)\n'
                '[https://label.example.org](https://destination.example.org)')
        self.assertEqual(content_links(text), [URL, 'https://destination.example.org'])
        self.assertIn('>https://label.example.org</a>', post_format(text))

    def test_raw_links_preserve_formatting_and_never_accept_credentials_or_scripts(self):
        self.assertIn('<strong><a href="https://example.org"', post_format('**https://example.org**'))
        for value in ['https://user:password@example.org', 'https://:password@example.org',
                      'javascript:alert(1)', 'data:text/html,bad', 'https://[invalid']:
            self.assertNotIn('<a ', post_format(value))
        self.assertNotIn('<script>', post_format('https://example.org/<script>alert(1)</script>'))


class MetadataTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @patch('discussions.link_previews.public_target', return_value=(SimpleNamespace(scheme='https'), 'images.example.org', PUBLIC[0]))
    @patch('discussions.link_previews.fetch_public')
    def test_open_graph_metadata_is_bounded_and_cached(self, fetch, target):
        fetch.return_value = ('<head><title>Fallback</title><meta property="og:title" content="Archive &amp; memory">'
                              '<meta property="og:description" content="Lasting discussions">'
                              '<meta property="og:image" content="/cover.jpg"></head>', 'https://example.org/archive')
        result = get_link_preview(URL)
        self.assertEqual(result['title'], 'Archive & memory')
        self.assertEqual(result['description'], 'Lasting discussions')
        self.assertEqual(result['image'], 'https://example.org/cover.jpg')
        self.assertEqual(get_link_preview(URL), result)
        fetch.assert_called_once()

    @patch('discussions.link_previews.fetch_public')
    def test_youtube_watch_short_and_mobile_urls_use_oembed_and_thumbnail(self, fetch):
        fetch.return_value = ('{"title":"The next Elder Scrolls", "author_name":"Bethesda"}', '')
        for url in ['https://www.youtube.com/watch?v=mFu8t9735IY', 'https://youtu.be/mFu8t9735IY',
                    'https://m.youtube.com/shorts/mFu8t9735IY']:
            result = get_link_preview(url)
            self.assertEqual(result['title'], 'The next Elder Scrolls')
            self.assertEqual(result['image'], 'https://i.ytimg.com/vi/mFu8t9735IY/hqdefault.jpg')
            self.assertEqual(result['url'], url)

    @patch('discussions.link_previews.fetch_public', side_effect=TimeoutError)
    def test_timeout_keeps_clickable_fallback_and_is_negative_cached(self, fetch):
        result = get_link_preview(URL)
        self.assertEqual(result['title'], URL)
        self.assertEqual(result['image'], '')
        self.assertEqual(get_link_preview(URL), result)
        fetch.assert_called_once()

    @patch('discussions.link_previews.socket.getaddrinfo')
    def test_rejects_private_dns_answers_credentials_and_non_web_ports(self, resolve):
        for ip in [
            '127.0.0.1', '10.0.0.1', '169.254.169.254', '100.64.0.1', '::1',
            'fc00::1', '::ffff:127.0.0.1', '224.0.0.1', '64:ff9b::a00:1',
            '2002:a00:1::1', '2001:0:4136:e378:8000:63bf:3fff:fdd2',
        ]:
            resolve.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, 443))]
            with self.subTest(ip=ip), self.assertRaises(ValueError):
                public_target(URL)
        resolve.return_value = PUBLIC + [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('10.0.0.1', 443))]
        with self.assertRaises(ValueError):
            public_target(URL)
        for url in ['file:///etc/passwd', 'https://user@example.org', 'https://example.org:8000', 'https://example.org\\@127.0.0.1']:
            resolve.reset_mock()
            with self.subTest(url=url), self.assertRaises(ValueError):
                public_target(url)
            resolve.assert_not_called()

    def test_dns_timeout_does_not_wait_for_the_resolver(self):
        finished = Event()
        release = Event()

        def lookup(*args, **kwargs):
            try:
                release.wait(timeout=2)
                return PUBLIC
            finally:
                finished.set()

        with patch('discussions.link_previews.socket.getaddrinfo', side_effect=lookup):
            try:
                with self.assertRaises(TimeoutError):
                    public_target(URL, deadline=time.monotonic() + 0.1)
                self.assertFalse(finished.is_set())
            finally:
                release.set()
            self.assertTrue(finished.wait(timeout=2))

    @patch('discussions.link_previews.socket.socket')
    @patch('discussions.link_previews.socket.getaddrinfo', return_value=PUBLIC)
    @patch('discussions.link_previews.ssl.create_default_context')
    @patch('discussions.link_previews.http.client.HTTPConnection')
    def test_http_deadline_interrupts_a_blocked_header_read(self, connection, tls, resolve, sock):
        interrupted = Event()
        received_headers = Event()
        tls.return_value.wrap_socket.return_value.shutdown.side_effect = lambda _how: interrupted.set()

        def receive_headers():
            received_headers.set()
            self.assertTrue(interrupted.wait(timeout=2))
            return connection.return_value.getresponse.return_value

        connection.return_value.getresponse.side_effect = receive_headers
        with self.assertRaises(TimeoutError):
            fetch_public(URL, deadline=time.monotonic() + 0.25)
        self.assertTrue(received_headers.is_set())

    @patch('discussions.link_previews.socket.socket')
    @patch('discussions.link_previews.socket.getaddrinfo', return_value=PUBLIC)
    @patch('discussions.link_previews.ssl.create_default_context')
    @patch('discussions.link_previews.http.client.HTTPConnection')
    def test_connection_is_pinned_and_response_read_is_bounded(self, connection, tls, resolve, sock):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.getheader.side_effect = lambda name, default=None: {'Content-Type': 'text/html'}.get(name, default)
        response.read1.side_effect = lambda size: b'a' * size
        text, _ = fetch_public(URL)
        self.assertEqual(len(text), MAX_BYTES)
        sock.return_value.connect.assert_called_once_with(PUBLIC[0][4])
        tls.return_value.wrap_socket.assert_called_once_with(sock.return_value, server_hostname='example.org')
        resolve.assert_called_once()
        connection.return_value.close.assert_called_once()

    @patch('discussions.link_previews.socket.socket')
    @patch('discussions.link_previews.socket.getaddrinfo')
    @patch('discussions.link_previews.ssl.create_default_context')
    @patch('discussions.link_previews.http.client.HTTPConnection')
    def test_redirects_to_private_network_are_rejected_before_connect(self, connection, tls, resolve, sock):
        resolve.side_effect = [PUBLIC, [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443))]]
        response = connection.return_value.getresponse.return_value
        response.status = 302
        response.getheader.return_value = 'https://internal.example.org'
        with self.assertRaises(ValueError):
            fetch_public(URL)
        sock.return_value.connect.assert_called_once()


@override_settings(ROOT_URLCONF='anbloq.urls', ALLOWED_HOSTS=['testserver'])
class LinkPreviewIntegrationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='link-author')
        self.category = Category.objects.create(name='Link archives', slug='link-archives')
        self.post = Post.objects.create(author=self.user, category=self.category, title='Archive links', content=URL)
        self.endpoint = reverse('post_link_preview', kwargs={'slug': self.post.slug})
        cache.clear()

    def test_existing_posts_get_preview_cards_without_fetching_during_render(self):
        with patch('discussions.link_previews.fetch_public') as fetch:
            html = render_to_string('discussions/components/post_card.html', {'post': self.post})
        self.assertIn('data-link-preview ', html)
        self.assertIn('href="https://example.org/archive?a=1&amp;b=2"', html)
        fetch.assert_not_called()

    def test_preview_sits_between_its_link_line_and_following_text(self):
        for separator in ['\n', '\n\n']:
            with self.subTest(separator=separator):
                self.post.content = URL + separator + 'Discussion continues here.'
                detail = content_body(self.post)
                feed = render_to_string('discussions/components/post_card.html', {'post': self.post})
                for rendered in [detail, feed]:
                    self.assertLess(rendered.index('</a></p>'), rendered.index('data-link-preview '))
                    self.assertLess(rendered.index('data-link-preview '), rendered.index('Discussion continues here.'))
                    self.assertNotIn('<p><article', rendered)

    def test_each_distinct_link_gets_a_card_in_place_in_lists_and_quotes(self):
        second = 'https://example.net/history'
        self.post.content = f'- [Archive]({URL})\n- Another list item.\n\n> {second}\n> Quote continues.\n\n{URL}'
        html = content_body(self.post)
        self.assertEqual(html.count('data-link-preview '), 2)
        first_card, second_card = [match.start() for match in re.finditer('data-link-preview ', html)]
        self.assertLess(first_card, html.index('</li><li>Another list item.'))
        self.assertLess(html.index('<blockquote>'), second_card)
        self.assertLess(second_card, html.index('Quote continues.'))

    def test_feed_does_not_show_orphan_cards_for_links_beyond_the_excerpt(self):
        self.post.content = ('Archive context ' * 40) + '\n\n' + URL
        html = render_to_string('discussions/components/post_card.html', {'post': self.post})
        self.assertNotIn('data-link-preview ', html)
        self.assertIn('data-link-preview ', content_body(self.post))

    def test_preview_placement_never_trusts_unescaped_input(self):
        html = with_link_previews(f'<script>alert(1)</script> {URL}', self.post)
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)

    def test_disabled_preview_stays_disabled_after_save_and_edit(self):
        data = RequestFactory().post('/', {'title': 'Archive links', 'content': URL, 'category': self.category.pk,
                                          'show_link_previews': 'on', 'link_preview_exclusions': json.dumps([URL])}).POST
        form = PostForm(data=data, instance=self.post, user=self.user)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.post.refresh_from_db()
        self.assertEqual(self.post.link_preview_exclusions, [URL])
        html = render_to_string('discussions/components/post_card.html', {'post': self.post})
        self.assertNotIn('data-link-preview ', html)
        self.assertIn('href="https://example.org/archive?a=1&amp;b=2"', html)
        self.assertEqual(PostForm(instance=self.post).initial['link_preview_exclusions'], [URL])
        self.assertEqual(self.client.get(self.endpoint, {'url': URL}).status_code, 404)

    def test_global_toggle_and_invalid_settings(self):
        data = RequestFactory().post('/', {'title': 'Archive links', 'content': URL, 'category': self.category.pk}).POST
        form = PostForm(data=data, instance=self.post, user=self.user)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(form.save().show_link_previews)
        for invalid in ['"not a list"', '{}', '[1]']:
            invalid_data = data.copy()
            invalid_data['link_preview_exclusions'] = invalid
            form = PostForm(data=invalid_data, instance=self.post)
            self.assertFalse(form.is_valid())
            self.assertIn('link_preview_exclusions', form.errors)

    @patch('discussions.views.editor.get_link_preview', return_value={'title': 'Archive'})
    def test_public_endpoint_only_fetches_visible_post_links(self, fetch):
        self.assertEqual(self.client.get(self.endpoint, {'url': URL}).status_code, 200)
        fetch.assert_called_once_with(URL)
        fetch.reset_mock()
        self.assertEqual(self.client.get(self.endpoint, {'url': 'https://unrelated.example.org'}).status_code, 404)
        self.post.is_nsfw = True
        self.post.save()
        self.assertEqual(self.client.get(self.endpoint, {'url': URL}).status_code, 404)
        self.post.deleted = True
        self.post.save()
        self.assertEqual(self.client.get(self.endpoint, {'url': URL}).status_code, 404)
        fetch.assert_not_called()

    @patch('discussions.views.editor.get_link_preview')
    def test_blog_preview_endpoint_cannot_fetch_story_links(self, fetch):
        Post.objects.filter(pk=self.post.pk).update(post_type=Post.PostType.TRACE)
        self.assertEqual(self.client.get(self.endpoint, {'url': URL}).status_code, 404)
        fetch.assert_not_called()

    @patch('discussions.views.editor.get_link_preview', return_value={'title': 'Archive'})
    def test_editor_endpoint_requires_login_valid_url_and_rate_limit(self, fetch):
        factory = RequestFactory()
        def request(url=URL):
            req = factory.post('/blogs/editor/link-preview/', {'url': url})
            req.user = self.user
            return req
        req = request()
        req.user = AnonymousUser()
        self.assertEqual(editor_link_preview(req).status_code, 302)
        with patch('discussions.views.editor.request_is_limited', return_value=False):
            self.assertEqual(editor_link_preview(request()).status_code, 200)
            self.assertEqual(editor_link_preview(request('javascript:alert(1)')).status_code, 400)
        with patch('discussions.views.editor.request_is_limited', return_value=True):
            self.assertEqual(editor_link_preview(request()).status_code, 429)
        fetch.assert_called_once()

    def test_composer_copy_is_translated_and_manual_link_panel_is_removed(self):
        for language in ['en', 'de', 'es', 'fr', 'pt', 'ru', 'ar', 'hi']:
            with self.subTest(language=language), translation.override(language):
                form = PostForm(instance=self.post)
                html = render_to_string('discussions/components/form_fields.html', {'form': form})
                self.assertIn('data-composer-link-previews', html)
                self.assertNotIn('data-editor-link-panel', html)
                self.assertIn(translation.gettext('Show link previews'), html)
                if language != 'en':
                    self.assertNotEqual(translation.gettext('Hide preview'), 'Hide preview')
