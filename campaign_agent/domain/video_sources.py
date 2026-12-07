"""Canonical syntax only. Names and URL shapes never attest channel identity."""
import re
from urllib.parse import parse_qs, unquote, urlsplit

VIDEO = re.compile(r'[A-Za-z0-9_-]{11}')
CHANNEL = re.compile(r'UC[A-Za-z0-9_-]{22}')
HANDLE = re.compile(r'@[\w.-]{3,30}', re.UNICODE)


def source_reference(text):
    value = text.rstrip('.,;!?)')
    if VIDEO.fullmatch(value):
        return {'kind': 'video', 'id': value}
    if CHANNEL.fullmatch(value):
        return {'kind': 'channel', 'id': value}
    if HANDLE.fullmatch(value):
        return {'kind': 'handle', 'id': value}
    try:
        url = urlsplit(value)
        if url.scheme not in {'http', 'https'} or url.username or url.password or url.port is not None:
            return {'kind': 'unsupported', 'id': value}
        host = url.hostname
        parts = unquote(url.path).strip('/').split('/')
        if host == 'youtu.be' and len(parts) == 1 and VIDEO.fullmatch(parts[0]):
            return {'kind': 'video', 'id': parts[0]}
        if host not in {'youtube.com', 'www.youtube.com', 'm.youtube.com'}:
            return {'kind': 'unsupported', 'id': value}
        if url.path == '/watch':
            ids = parse_qs(url.query).get('v', [])
            if len(ids) == 1 and VIDEO.fullmatch(ids[0]):
                return {'kind': 'video', 'id': ids[0]}
        if len(parts) == 2 and parts[0] in {'shorts', 'embed'} and VIDEO.fullmatch(parts[1]):
            return {'kind': 'video', 'id': parts[1]}
        if len(parts) in {1, 2} and HANDLE.fullmatch(parts[0]) and (len(parts) == 1 or parts[1] in {'videos', 'shorts'}):
            return {'kind': 'handle', 'id': parts[0]}
        if len(parts) in {2, 3} and parts[0] == 'channel' and CHANNEL.fullmatch(parts[1]) and (len(parts) == 2 or parts[2] in {'videos', 'shorts'}):
            return {'kind': 'channel', 'id': parts[1]}
        return {'kind': 'unresolved_channel', 'id': value}
    except ValueError:
        return {'kind': 'unsupported', 'id': value}


def requested_sources(request):
    tokens = re.findall(r'https?://[^\s<>]+|(?<![\w/])@[\w.-]+|\bUC[A-Za-z0-9_-]{22}\b|\b[A-Za-z0-9_-]{11}\b', request)
    # Raw IDs are admitted only as standalone inputs, not arbitrary eleven-letter words.
    tokens = [x for x in tokens if x.startswith(('http', '@', 'UC')) or x in request.split() and any(c.isdigit() for c in x)]
    if not 1 <= len(tokens) <= 10:
        raise ValueError('Supply 1–10 explicit YouTube video/channel links or handles. Custom URLs need a channel ID or handle.')
    unique = {}
    for text in tokens:
        item = source_reference(text)
        unique.setdefault((item['kind'], item['id']), {**item, 'input': text})
    return list(unique.values())
