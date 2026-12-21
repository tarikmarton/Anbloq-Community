"""Bounded, cached Open Graph previews; external HTML is never rendered."""

import hashlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit, urlunsplit

from django.core.cache import cache

MAX_BYTES = 256 * 1024
FETCH_SECONDS = 5
CACHE_SECONDS = 24 * 60 * 60
PUBLIC_IPV6 = ipaddress.IPv6Network('2000::/3')
DNS_WORKERS = 2
dns_pool = ThreadPoolExecutor(max_workers=DNS_WORKERS, thread_name_prefix='preview-dns')
dns_slots = threading.BoundedSemaphore(DNS_WORKERS)


def remaining_time(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError('Preview timeout')
    return remaining


def resolve_addresses(host, port, deadline):
    # getaddrinfo has no timeout. Keep timed-out lookups from queuing more work.
    remaining_time(deadline)
    if not dns_slots.acquire(blocking=False):
        raise TimeoutError('Preview DNS busy')
    try:
        lookup = dns_pool.submit(socket.getaddrinfo, host, port, type=socket.SOCK_STREAM)
    except RuntimeError:
        dns_slots.release()
        raise
    lookup.add_done_callback(lambda _lookup: dns_slots.release())
    return lookup.result(timeout=remaining_time(deadline))


def public_target(url, *, deadline=None):
    """Validate every DNS answer and pin the connection to a checked address."""
    if len(url) > 4096 or re.search(r'[\s\x00-\x20\x7f\\]', url):
        raise ValueError('Invalid preview URL')
    parts = urlsplit(url)
    if parts.scheme not in {'http', 'https'} or not parts.hostname or parts.username is not None or parts.password is not None:
        raise ValueError('Invalid preview URL')
    port = 443 if parts.scheme == 'https' else 80
    if parts.port not in {None, port}:
        raise ValueError('Unsupported port')
    host = parts.hostname.encode('idna').decode('ascii')
    if deadline is None:
        deadline = time.monotonic() + FETCH_SECONDS
    addresses = resolve_addresses(host, port, deadline)
    if not addresses:
        raise ValueError('No address')
    for _family, _kind, _protocol, _name, address in addresses:
        ip = ipaddress.ip_address(address[0])
        if not ip.is_global or ip.is_multicast:
            raise ValueError('Private preview destination')
        if isinstance(ip, ipaddress.IPv6Address) and (
            ip not in PUBLIC_IPV6 or ip.sixtofour is not None or ip.teredo is not None
        ):
            raise ValueError('Private preview destination')
    return parts, host, addresses[0]


def interrupt_socket(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def fetch_public(url, *, accept='text/html,application/xhtml+xml', deadline=None):
    """No proxies, cookies, credentials, or unchecked redirects/DNS re-resolution."""
    if deadline is None:
        deadline = time.monotonic() + FETCH_SECONDS
    for _ in range(4):
        parts, host, address = public_target(url, deadline=deadline)
        remaining = remaining_time(deadline)
        family, kind, protocol, _name, sockaddr = address
        sock = socket.socket(family, kind, protocol)
        connection = http.client.HTTPConnection(host, timeout=min(2, remaining))
        timer = None
        response = None
        try:
            sock.settimeout(min(2, remaining))
            sock.connect(sockaddr)
            if parts.scheme == 'https':
                sock.settimeout(min(2, remaining_time(deadline)))
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
            connection.sock = sock
            # A socket idle timeout alone allows a peer to drip-feed HTTP headers.
            timer = threading.Timer(remaining_time(deadline), interrupt_socket, args=(sock,))
            timer.daemon = True
            timer.start()
            path = quote(urlunsplit(('', '', parts.path or '/', parts.query, '')), safe="/%?=&:+,;@!$'()*~-._")
            connection.request('GET', path, headers={
                'Host': f'[{host}]' if ':' in host else host,
                'User-Agent': 'Anbloq-LinkPreview/1.0', 'Accept': accept,
                'Accept-Encoding': 'identity', 'Connection': 'close',
            })
            response = connection.getresponse()
            remaining_time(deadline)
            if response.status in {301, 302, 303, 307, 308}:
                location = response.getheader('Location')
                if not location:
                    raise ValueError('Missing redirect')
                url = urljoin(url, location)
                continue
            if response.status != 200 or response.getheader('Content-Encoding', 'identity').lower() != 'identity':
                raise ValueError('Unsupported preview response')
            content_type = response.getheader('Content-Type', '').lower()
            allowed = {'application/json'} if accept == 'application/json' else {'text/html', 'application/xhtml+xml'}
            if content_type.split(';')[0].strip() not in allowed:
                raise ValueError('Unsupported preview content')
            body = bytearray()
            while len(body) < MAX_BYTES:
                sock.settimeout(min(2, remaining_time(deadline)))
                chunk = response.read1(min(16384, MAX_BYTES - len(body)))
                if not chunk:
                    break
                body.extend(chunk)
                if accept != 'application/json' and b'</head>' in body.lower():
                    break
            remaining_time(deadline)
            charset = re.search(r'charset=([\w-]+)', content_type)
            encoding = charset.group(1) if charset else 'utf-8'
            try:
                text = body.decode(encoding, errors='replace')
            except LookupError:
                text = body.decode('utf-8', errors='replace')
            return text, url
        finally:
            if timer is not None:
                timer.cancel()
            if response is not None:
                response.close()
            connection.close()
            sock.close()
    raise ValueError('Too many redirects')


class PreviewParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.title = []
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'meta':
            key = (attrs.get('property') or attrs.get('name') or '').lower()
            if key and attrs.get('content'):
                self.meta.setdefault(key, attrs['content'])
        elif tag == 'title':
            self.in_title = True

    def handle_endtag(self, tag):
        if tag == 'title':
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)


def clean_text(value, limit):
    return ' '.join(str(value or '').split())[:limit]


def youtube_video(url):
    parts = urlsplit(url)
    if parts.hostname in {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'}:
        video = parse_qs(parts.query).get('v', [''])[0]
        if parts.path.startswith(('/shorts/', '/embed/', '/live/')):
            video = parts.path.split('/')[2]
    elif parts.hostname == 'youtu.be':
        video = parts.path.strip('/').split('/')[0]
    else:
        return None
    return video if re.fullmatch(r'[A-Za-z0-9_-]{11}', video) else None


def get_link_preview(url):
    key = 'link-preview:v2:' + hashlib.sha256(url.encode()).hexdigest()
    cached = cache.get(key)
    if cached is not None:
        return cached
    preview = {'url': url, 'domain': urlsplit(url).hostname, 'title': url, 'description': '', 'image': ''}
    success = False
    deadline = time.monotonic() + FETCH_SECONDS
    try:
        video = youtube_video(url)
        if video:
            canonical = 'https://www.youtube.com/watch?' + urlencode({'v': video})
            preview['image'] = f'https://i.ytimg.com/vi/{video}/hqdefault.jpg'
            text, _ = fetch_public(
                'https://www.youtube.com/oembed?' + urlencode({'url': canonical, 'format': 'json'}),
                accept='application/json', deadline=deadline,
            )
            data = json.loads(text)
            if not isinstance(data, dict):
                raise ValueError('Invalid video metadata')
            preview['title'] = clean_text(data.get('title'), 300) or url
            preview['description'] = clean_text(data.get('author_name'), 500)
        else:
            text, final_url = fetch_public(url, deadline=deadline)
            parser = PreviewParser()
            parser.feed(text)
            meta = parser.meta
            preview['title'] = clean_text(meta.get('og:title') or meta.get('twitter:title') or ''.join(parser.title), 300) or url
            preview['description'] = clean_text(meta.get('og:description') or meta.get('twitter:description') or meta.get('description'), 500)
            image = urljoin(final_url, meta.get('og:image:secure_url') or meta.get('og:image') or meta.get('twitter:image') or '')
            if image and image != final_url:
                try:
                    image_parts, _, _ = public_target(image, deadline=deadline)
                    if image_parts.scheme == 'https':
                        preview['image'] = image
                except (ValueError, OSError, UnicodeError):
                    pass
        success = True
    except (ValueError, OSError, UnicodeError, http.client.HTTPException):
        pass
    cache.set(key, preview, CACHE_SECONDS if success else 10 * 60)
    return preview
