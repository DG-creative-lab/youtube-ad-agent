"""Bounded source data and context selection; never execution authority."""
import json
import re
from urllib.parse import urlsplit

KINDS = ('product_note', 'claim', 'writing_guidance', 'preference', 'reference')
STATES = ('proposed', 'effective', 'retired')
IDENTITY = re.compile(r'[a-f0-9]{32}')
MAX_RECORDS = 100
CONTEXT_BYTES = 6000


def identity(value):
    if not isinstance(value, str) or not IDENTITY.fullmatch(value):
        raise ValueError('Use a valid Knowledge or operation reference.')
    return value


def content(title, kind, text, source_url):
    if (not isinstance(title, str) or not 0 < len(title.strip()) <= 120
            or not isinstance(kind, str) or kind not in KINDS
            or not isinstance(text, str) or not 0 < len(text.strip()) <= 4000
            or not isinstance(source_url, str) or len(source_url) > 1000):
        raise ValueError('Enter a title, supported type and text of up to 4,000 characters.')
    source_url = source_url.strip()
    if source_url:
        try:
            url = urlsplit(source_url)
            valid = url.scheme in ('https', 'http') and url.hostname and not url.username and not url.password
        except ValueError:
            valid = False
        if not valid or any(c.isspace() or ord(c) < 32 for c in source_url):
            raise ValueError('Use an HTTP(S) reference without credentials or spaces.')
    if kind == 'reference' and not source_url:
        raise ValueError('Add the source URL for a reference.')
    return dict(title=title.strip(), kind=kind, text=text.strip(), source_url=source_url)


def context(records):
    included, excluded = [], []
    omitted = {'proposed': 0, 'retired': 0, 'over_budget': 0}
    def exclude(record, reason):
        omitted[reason] += 1
        excluded.append({**{k:record[k] for k in ('id','version','title','kind')}, 'reason':reason})
    for record in records:
        if record['status'] != 'effective':
            exclude(record, record['status'])
            continue
        candidate = {key: record[key] for key in ('id', 'version', 'title', 'kind', 'text', 'source_url', 'status')}
        if len(json.dumps(json.dumps(included + [candidate])).encode()) > CONTEXT_BYTES:
            exclude(record, 'over_budget')
        else:
            included.append(candidate)
    return {'schema': 'workspace-knowledge-context/v1', 'sources': included,
            'omitted': omitted, 'omitted_sources': excluded, 'total': len(records), 'content_budget_bytes': CONTEXT_BYTES}
