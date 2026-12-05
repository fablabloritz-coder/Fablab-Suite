"""Découverte et lecture de favicons HTTP(S) pour FabHome."""

import re
from html import unescape
from urllib.parse import urljoin, urlparse
from urllib.request import Request

from routes import outbound

USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
)
MAX_BYTES = 512 * 1024
CONTENT_TYPES = {
    'image/png',
    'image/jpeg',
    'image/gif',
    'image/webp',
    'image/x-icon',
    'image/vnd.microsoft.icon',
}
STANDARD_PATHS = ('/favicon.ico', '/apple-touch-icon.png')


def ssl_context():
    return outbound.ssl_context()


def urlopen(request, timeout=3, context=None):
    """Point d'entrée unique des fetch favicon, avec redirections contrôlées."""
    return outbound.open_checked(
        request, timeout=timeout, allow_private=True, allow_loopback=False)


def normalize_url(value):
    """Normalise une URL et refuse tout ce qui n'est pas HTTP(S)."""
    value = (value or '').strip()
    if not value:
        return None
    if '://' not in value:
        value = 'https://' + value
    try:
        parsed = urlparse(value)
    except ValueError:
        return None
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        return None
    return parsed


def is_http_url(value):
    try:
        parsed = urlparse(value)
    except (TypeError, ValueError):
        return False
    return parsed.scheme in ('http', 'https') and bool(parsed.hostname)


def _page_urls(url, timeout):
    """Icônes déclarées par la page, de la plus grande à la plus petite."""
    parsed = normalize_url(url)
    if not parsed:
        return [], parsed
    page_url = parsed.geturl()
    try:
        request = Request(page_url, headers={'User-Agent': USER_AGENT})
        with urlopen(request, timeout=timeout, context=ssl_context()) as response:
            if not is_http_url(response.geturl()):
                return [], parsed
            page = response.read(256 * 1024).decode('utf-8', errors='ignore')
    except Exception:
        return [], parsed

    candidates = []
    for tag in re.findall(r'<link\s+[^>]*?>', page, re.IGNORECASE | re.DOTALL):
        rel_match = re.search(r'rel=["\']([^"\']*)["\']', tag, re.IGNORECASE)
        href_match = re.search(r'href=["\']([^"\']*)["\']', tag, re.IGNORECASE)
        if not rel_match or not href_match:
            continue
        rel = rel_match.group(1).lower()
        href = unescape(href_match.group(1)).strip()
        if not href or ('icon' not in rel and 'apple-touch' not in rel):
            continue
        try:
            candidate = urljoin(page_url, href)
        except ValueError:
            continue
        if not is_http_url(candidate):
            continue
        size = 0
        sizes_match = re.search(r'sizes=["\'](\d+)x\d+["\']', tag, re.IGNORECASE)
        if sizes_match:
            size = int(sizes_match.group(1))
        elif 'apple-touch' in rel:
            size = 180
        elif href.lower().split('?', 1)[0].endswith('.svg'):
            size = 512
        candidates.append((size, candidate))

    candidates.sort(key=lambda item: item[0], reverse=True)
    return [candidate for _, candidate in candidates], parsed


def favicon_urls(url, include_fallbacks=True, timeout=3):
    """URLs candidates d'une app, déclarées puis fallbacks standards."""
    try:
        declared, parsed = _page_urls(url, timeout)
    except Exception:
        declared, parsed = [], normalize_url(url)
    if not parsed:
        return []
    urls = list(declared)
    if include_fallbacks:
        base = f'{parsed.scheme}://{parsed.netloc}'
        urls.extend(base + path for path in STANDARD_PATHS)
    return list(dict.fromkeys(urls))


def fetch_image(url, timeout=3):
    """Télécharge une image raster sans dépasser la taille maximale."""
    parsed = normalize_url(url)
    if not parsed:
        return None
    request = Request(parsed.geturl(), headers={'User-Agent': USER_AGENT})
    with urlopen(request, timeout=timeout, context=ssl_context()) as response:
        if not is_http_url(response.geturl()):
            return None
        data = response.read(MAX_BYTES + 1)
        content_type = (response.headers.get('Content-Type') or '')
        content_type = content_type.split(';', 1)[0].strip().lower()
        if not data or len(data) > MAX_BYTES or content_type not in CONTENT_TYPES:
            return None
        return data, content_type
