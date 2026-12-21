from django.contrib.auth.models import User
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import translation

from accounts.urls import urlpatterns as account_urls
from discussions.models import Category, Post
from discussions.templatetags.post_formatting import feed_preview, post_excerpt, post_format
from discussions.urls import urlpatterns as discussion_urls

urlpatterns = discussion_urls + account_urls
GIF = 'https://media.giphy.com/media/archive123/giphy.gif'


class FeedMediaPreviewTests(SimpleTestCase):
    def test_extra_gifs_have_a_count_without_labels_or_network_requests(self):
        content = '\n\n'.join(f'![Hidden reaction {number}]({GIF})' for number in range(4))
        preview = feed_preview('Discussion before the GIFs.\n\n' + content + '\n\nDiscussion after the GIFs.')
        self.assertEqual(preview['hidden_gifs'], 1)
        self.assertEqual(preview['html'].count('<img '), 3)
        self.assertNotIn('Hidden reaction 3', preview['html'])
        self.assertIn('class="post-media-row"', preview['html'])
        self.assertIn('Discussion after the GIFs.', preview['html'])
        self.assertEqual(post_format(content).count('class="post-gif"'), 4)

    def test_code_examples_do_not_consume_the_media_budget_or_count(self):
        code = f'`![Inline code]({GIF})`\n\n```md\n![Code example]({GIF})\n```'
        preview = feed_preview(code + f'\n\n![Actual reaction]({GIF})')
        self.assertEqual(preview['hidden_gifs'], 0)
        self.assertEqual(preview['html'].count('class="post-gif"'), 1)

    def test_gifs_beyond_text_truncation_are_included_in_the_hidden_count(self):
        preview = feed_preview('context ' * 70 + f'\n\n![Later reaction]({GIF})')
        self.assertNotIn('<img ', preview['html'])
        self.assertEqual(preview['hidden_gifs'], 1)

    def test_long_provider_urls_at_the_excerpt_boundary_never_leak_markup(self):
        content = ('a ' * 990) + f'![Reaction]({GIF})'
        html = post_excerpt(content)
        self.assertNotIn('![', html)
        self.assertNotIn('https://', html)
        self.assertEqual(feed_preview(content)['hidden_gifs'], 1)


@override_settings(ROOT_URLCONF=__name__)
class FeedMediaCardTests(TestCase):
    def setUp(self):
        author = User.objects.create_user(username='gif-preview-author')
        category = Category.objects.create(name='GIF previews', slug='gif-previews')
        self.post = Post.objects.create(author=author, category=category, title='Three GIFs',
                                       content='\n\n'.join(f'![Reaction {n}]({GIF})' for n in range(4)))

    def render(self):
        return render_to_string('discussions/components/post_card.html', {'post': self.post})

    def test_card_has_three_gifs_and_an_accessible_link_to_more_content(self):
        with translation.override('de'):
            html = self.render()
        self.assertEqual(html.count('class="post-gif"'), 3)
        self.assertNotIn('Reaction 3', html)
        self.assertIn('Mehr lesen</a>', html)
        self.assertNotIn('weitere GIF', html)
        self.assertIn(f'href="{self.post.get_absolute_url()}#post-quote-source"', html)

    def test_single_gif_has_no_more_link_and_removed_posts_show_no_media(self):
        self.post.content = f'![Only reaction]({GIF})'
        self.assertNotIn('class="post-card__more-media"', self.render())
        self.post.deleted = True
        html = self.render()
        self.assertNotIn('class="post-gif"', html)
        self.assertNotIn('class="post-card__more-media"', html)

    def test_more_link_is_localized_in_every_supported_language(self):
        for language in ['en', 'de', 'es', 'fr', 'pt', 'ru', 'ar', 'hi']:
            with self.subTest(language=language), translation.override(language):
                html = self.render()
                label = translation.gettext('Read more')
                self.assertIn(label + '</a>', html)
                if language != 'en':
                    self.assertNotEqual(label, 'Read more')
