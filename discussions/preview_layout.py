"""Place preview cards at line boundaries in the escaped post renderer's HTML."""

from html.parser import HTMLParser


class PreviewPlacement(HTMLParser):
    def __init__(self, cards):
        super().__init__(convert_charrefs=False)
        self.cards = dict(cards)
        self.parts = []
        self.pending = []
        self.blocks = []

    def flush(self):
        self.parts.extend(self.pending)
        self.pending.clear()

    def handle_starttag(self, tag, attrs):
        if tag == 'br' and self.pending:
            # A rendered line has no open inline formatting here. Split its
            # paragraph so an article never ends up nested inside a <p>.
            if self.blocks and self.blocks[-1] == 'p':
                self.parts.append('</p>')
                self.flush()
                self.parts.append('<p>')
            else:
                self.flush()
            return
        self.parts.append(self.get_starttag_text())
        if tag in {'p', 'li', 'blockquote', 'h2', 'h3', 'h4'}:
            self.blocks.append(tag)
        if tag == 'a':
            attrs = dict(attrs)
            # Image links, GIF credits, and hashtags are not authored web links.
            if not attrs.get('class'):
                card = self.cards.pop(attrs.get('href'), None)
                if card:
                    self.pending.append(card)

    handle_startendtag = handle_starttag

    def handle_endtag(self, tag):
        if tag in {'li', 'blockquote'}:
            self.flush()
        self.parts.append(f'</{tag}>')
        if tag in {'p', 'h2', 'h3', 'h4'}:
            self.flush()
        if self.blocks and self.blocks[-1] == tag:
            self.blocks.pop()

    def handle_data(self, data):
        self.parts.append(data)

    def handle_entityref(self, name):
        self.parts.append(f'&{name};')

    def handle_charref(self, name):
        self.parts.append(f'&#{name};')


def place_preview_cards(rendered, cards):
    parser = PreviewPlacement(cards)
    parser.feed(str(rendered))
    parser.close()
    parser.flush()
    return ''.join(parser.parts)
