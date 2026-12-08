"""Official fixed-endpoint reads and a bounded, source/scoped memory cache."""
from collections import OrderedDict
from copy import deepcopy
import json
import re
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, HTTPRedirectHandler, build_opener

from campaign_agent.ports.video_metadata import CachedMetadata, MetadataUnavailable
from campaign_agent.domain.video_sources import VIDEO, CHANNEL, HANDLE

PARAMETERS = {'videos': {'part', 'id'}, 'channels': {'part', 'id', 'forHandle'},
              'playlistItems': {'part', 'playlistId', 'maxResults', 'pageToken'},
              'search': {'part','q','type','order','maxResults','regionCode','relevanceLanguage'}}


class _NoMetadataRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class YouTubeMetadata:
    source_kind = 'youtube_api'
    source_reference = 'YouTube Data API v3; public metadata'

    def __init__(self, key, *, transport=None):
        if not isinstance(key, str) or not key.strip():
            raise ValueError('An explicitly configured metadata key is required.')
        self._key = key
        self._transport = transport if transport is not None else build_opener(_NoMetadataRedirects()).open

    def fetch(self, resource, parameters, *, timeout):
        if resource not in PARAMETERS or not isinstance(parameters, dict) or set(parameters) - PARAMETERS[resource]:
            raise ValueError('Use a declared public metadata resource.')
        parts = parameters.get('part', '')
        allowed_parts = {'snippet','contentDetails','status'} if resource == 'videos' else {'snippet','contentDetails'}
        if not isinstance(parts, str) or not parts or not set(parts.split(',')) <= allowed_parts:
            raise ValueError('Use bounded public metadata parts.')
        if resource=='search':
            if (parts!='snippet' or parameters.get('type')!='video' or parameters.get('order')!='relevance'
                    or type(parameters.get('maxResults')) is not int or not 1<=parameters['maxResults']<=10
                    or not isinstance(parameters.get('q'),str) or not 1<=len(parameters['q'])<=200
                    or any(ord(c)<32 for c in parameters['q'])
                    or 'regionCode' in parameters and not re.fullmatch('[A-Z]{2}',str(parameters['regionCode']))
                    or 'relevanceLanguage' in parameters and not re.fullmatch(r'[a-z]{2}(?:-[A-Za-z]{2,4})?',str(parameters['relevanceLanguage']))):
                raise ValueError('Use a bounded video search and explicit country/language codes.')
        elif resource in {'videos','channels'}:
            ids = parameters.get('id')
            handle = parameters.get('forHandle')
            pattern = VIDEO if resource == 'videos' else CHANNEL
            if ids is not None:
                if not isinstance(ids, str) or not 1 <= len(ids.split(',')) <= 50 or any(not pattern.fullmatch(x) for x in ids.split(',')) or handle is not None:
                    raise ValueError('Use at most 50 canonical IDs and one filter.')
            elif resource != 'channels' or not isinstance(handle, str) or not HANDLE.fullmatch(handle):
                raise ValueError('Use canonical IDs or one explicit channel handle.')
        elif (not isinstance(parameters.get('playlistId'), str) or not 10 <= len(parameters['playlistId']) <= 100
              or type(parameters.get('maxResults')) is not int or not 1 <= parameters['maxResults'] <= 50
              or not isinstance(parameters.get('pageToken',''), str) or len(parameters.get('pageToken','')) > 500):
            raise ValueError('Use bounded playlist pagination.')
        if not 0 < timeout <= 20:
            raise ValueError('Use a bounded metadata timeout.')
        request = Request('https://www.googleapis.com/youtube/v3/'+resource+'?'+urlencode(parameters),
                          headers={'X-Goog-Api-Key': self._key})
        try:
            with self._transport(request, timeout=timeout) as response:
                raw = response.read(512_001)
                if len(raw) > 512_000:
                    raise MetadataUnavailable('invalid_response')
                value = json.loads(raw)
            if not isinstance(value, dict) or not isinstance(value.get('items'), list):
                raise MetadataUnavailable('invalid_response')
            return value
        except HTTPError as error:
            # Provider bodies/URLs can contain credentials or untrusted prose.
            code = 'access_denied' if error.code in (401, 403) else 'unavailable'
            try:
                body = json.loads(error.read(4096))
                reasons = {row.get('reason') for row in body.get('error', {}).get('errors', []) if isinstance(row, dict)}
                if reasons & {'quotaExceeded', 'dailyLimitExceeded'}:
                    code = 'quota_exhausted'
            except (ValueError, TypeError, AttributeError, OSError):
                pass
            finally:
                error.close()
            raise MetadataUnavailable(code) from None
        except (OSError, ValueError, TypeError):
            raise MetadataUnavailable('unavailable') from None


class MemoryMetadataCache:
    def __init__(self, *, ttl=3600, capacity=100):
        if not 0 < ttl <= 3600 or not 1 <= capacity <= 100:
            raise ValueError('Use a small, short-lived metadata cache.')
        self.ttl, self.capacity, self.rows, self.lock = ttl, capacity, OrderedDict(), Lock()

    def get(self, scope, source, key, now):
        with self.lock:
            for ident in list(self.rows):
                stamp = self.rows[ident].fetched_at
                if not stamp <= now < stamp + self.ttl:
                    del self.rows[ident]
            ident = scope, source, key
            row = self.rows.get(ident)
            if row:
                self.rows.move_to_end(ident)
            return deepcopy(row)

    def put(self, scope, source, key, value):
        with self.lock:
            self.rows[scope, source, key] = deepcopy(value)
            self.rows.move_to_end((scope, source, key))
            while len(self.rows) > self.capacity:
                self.rows.popitem(last=False)

    def clear(self, scope=None):
        with self.lock:
            for ident in list(self.rows):
                if scope is None or ident[0] == scope:
                    del self.rows[ident]

    def purge(self, now):
        with self.lock:
            for ident in list(self.rows):
                if not self.rows[ident].fetched_at <= now < self.rows[ident].fetched_at + self.ttl:
                    del self.rows[ident]
