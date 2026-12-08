"""Bounded metadata collection; no persistence, inference, placement or effect authority."""
from dataclasses import dataclass
from typing import Callable
import re

from campaign_agent.domain.contextual_ranking import description_overlap
from campaign_agent.domain.fingerprints import package_fingerprint
from campaign_agent.domain.video_sources import VIDEO, CHANNEL, requested_sources
from campaign_agent.ports.video_metadata import CachedMetadata, MetadataCache, MetadataUnavailable, VideoMetadata


@dataclass(frozen=True)
class DiscoveryLimits:
    requests: int = 12
    pages_per_channel: int = 2
    videos: int = 50
    seconds: float = 10

    def __post_init__(self):
        if (type(self.requests) is not int or not 1 <= self.requests <= 12
                or type(self.pages_per_channel) is not int or not 1 <= self.pages_per_channel <= 2
                or type(self.videos) is not int or not 1 <= self.videos <= 50
                or type(self.seconds) not in (int, float) or not 0 < self.seconds <= 10):
            raise ValueError('Discovery requires bounded request, page, result and time limits.')


class VideoDiscovery:
    def __init__(self, metadata: VideoMetadata, cache: MetadataCache, *, clock: Callable[[], float], timer: Callable[[], float]):
        self.metadata, self.cache, self.clock, self.timer = metadata, cache, clock, timer

    def collect(self, request, task, scope, *, limits=DiscoveryLimits(), discovery_plan=None):
        sources = requested_sources(request) if discovery_plan is None else []
        task_terms = ' '.join(word for word in re.findall(r'[a-z0-9]+', task.casefold())
                              if word not in {'a','an','and','the','to','for','of','in','on','with','our','we','let','viewers','can','use','it','this'})
        started = self.timer()
        stats = {'requests': 0, 'quota_units': 0, 'cache_hits': 0, 'pages': 0}
        excluded, candidates, origins = [], [], {}
        times, observations = {}, []
        stopped = []

        def omit(reference, status):
            excluded.append({'reference': reference, 'status': status})

        def fetch(resource, parameters, reference):
            if stopped:
                omit(reference, stopped[0])
                return None
            remaining = limits.seconds - (self.timer() - started)
            if remaining <= 0:
                omit(reference, 'time_limit')
                return None
            key = package_fingerprint({'resource': resource, 'parameters': parameters})
            cached = self.cache.get(scope, self.metadata.source_kind, key, self.clock())
            if cached:
                stats['cache_hits'] += 1
                observations.append({'resource':resource,'parameters':dict(parameters),'fetched_at':cached.fetched_at,'cache_hit':True})
                return cached
            if stats['requests'] >= limits.requests:
                omit(reference, 'quota_limit')
                return None
            stats['requests'] += 1
            stats['quota_units'] += 1  # Each of these three list endpoints costs one unit.
            try:
                value = self.metadata.fetch(resource, parameters, timeout=remaining)
                if (not isinstance(value, dict) or not isinstance(value.get('items'), list)
                        or len(value['items']) > (parameters['maxResults'] if resource=='search' else 50) or any(not isinstance(row, dict) for row in value['items'])
                        or ('nextPageToken' in value and (not isinstance(value['nextPageToken'], str) or len(value['nextPageToken']) > 500))):
                    raise MetadataUnavailable('invalid_response')
                if self.timer() - started >= limits.seconds:
                    omit(reference, 'time_limit')
                    return None
                result = CachedMetadata(value, self.clock())
                self.cache.put(scope, self.metadata.source_kind, key, result)
                observations.append({'resource':resource,'parameters':dict(parameters),'fetched_at':result.fetched_at,'cache_hit':False})
                return result
            except MetadataUnavailable as error:
                omit(reference, error.code)
                if error.code in {'quota_exhausted', 'access_denied'}:
                    stopped.append(error.code)
                return None

        def add_video(video, reference):
            if not isinstance(video, str) or not VIDEO.fullmatch(video):
                omit(reference, 'invalid_response')
                return
            if video not in origins and len(origins) >= limits.videos:
                omit(reference, 'result_limit')
                return
            origins.setdefault(video, [])
            if reference not in origins[video]:
                origins[video].append(reference)

        if discovery_plan is not None:
            parameters=dict(part='snippet',type='video',order='relevance',q=discovery_plan['query'],maxResults=discovery_plan['max_results'])
            if discovery_plan['country']:parameters['regionCode']=discovery_plan['country']
            if discovery_plan['language']:parameters['relevanceLanguage']=discovery_plan['language']
            found=fetch('search',parameters,'Search: '+discovery_plan['query'])
            if found:
                for row in found.value['items']:
                    ident=row.get('id',{})
                    add_video(ident.get('videoId') if isinstance(ident,dict) else None,'Search: '+discovery_plan['query'])
                if not found.value['items']:omit('Search: '+discovery_plan['query'],'no_search_results')
                if found.value.get('nextPageToken'):omit('Search: '+discovery_plan['query'],'search_page_limit')
        for source in sources:
            kind, ident = source['kind'], source['id']
            if kind == 'video':
                add_video(ident, source['input'])
                continue
            if kind not in {'channel', 'handle'}:
                omit(source['input'], kind)
                continue
            found = fetch('channels', {'part': 'snippet,contentDetails', 'id' if kind == 'channel' else 'forHandle': ident}, source['input'])
            if found is None:
                continue
            rows = found.value['items']
            if not rows:
                omit(source['input'], 'unavailable_channel')
                continue
            if len(rows) != 1 or not isinstance(rows[0].get('id'), str) or not CHANNEL.fullmatch(rows[0]['id']) or kind == 'channel' and rows[0]['id'] != ident:
                omit(source['input'], 'invalid_response')
                continue
            details = rows[0].get('contentDetails', {})
            related = details.get('relatedPlaylists', {}) if isinstance(details, dict) else {}
            uploads = related.get('uploads') if isinstance(related, dict) else None
            if not isinstance(uploads, str) or not re.fullmatch(r'[A-Za-z0-9_-]{10,100}', uploads):
                omit(source['input'], 'uploads_unavailable')
                continue
            token, seen_tokens, any_items = '', set(), False
            for _ in range(limits.pages_per_channel):
                page = fetch('playlistItems', {'part': 'contentDetails', 'playlistId': uploads,
                    'maxResults': min(50, limits.videos), **({'pageToken': token} if token else {})}, source['input'])
                if page is None:
                    break
                stats['pages'] += 1
                any_items |= bool(page.value['items'])
                for row in page.value['items']:
                    details = row.get('contentDetails', {})
                    add_video(details.get('videoId') if isinstance(details, dict) else None, source['input'])
                token = page.value.get('nextPageToken', '')
                if not token:
                    if not any_items:
                        omit(source['input'], 'empty_channel')
                    break
                if token in seen_tokens:
                    omit(source['input'], 'pagination_cycle')
                    break
                seen_tokens.add(token)
            else:
                if token:
                    omit(source['input'], 'page_limit')

        if origins:
            found = fetch('videos', {'part': 'snippet,contentDetails,status', 'id': ','.join(origins)}, 'video metadata')
            if found:
                seen = set()
                for raw in found.value['items']:
                    video = raw.get('id')
                    if not isinstance(video, str) or video not in origins or video in seen:
                        omit('video metadata', 'invalid_response')
                        continue
                    seen.add(video)
                    snippet, details, status = raw.get('snippet'), raw.get('contentDetails'), raw.get('status', {})
                    if not isinstance(snippet, dict) or not isinstance(details, dict) or not isinstance(status, dict):
                        omit(video, 'invalid_response')
                        continue
                    if status.get('privacyStatus') == 'private':
                        omit(video, 'private')
                        continue
                    fields = {'title': snippet.get('title'), 'description': snippet.get('description', ''),
                              'channel_id': snippet.get('channelId'), 'channel_title': snippet.get('channelTitle', ''),
                              'published_at': snippet.get('publishedAt', ''), 'duration': details.get('duration', '')}
                    if any(not isinstance(v, str) or len(v) > (5000 if k == 'description' else 500) for k, v in fields.items()) or not CHANNEL.fullmatch(fields['channel_id']):
                        omit(video, 'invalid_response')
                        continue
                    allowed = self.metadata.source_kind == 'authored_fixture'
                    fit, terms = description_overlap(fields['description'], task_terms) if allowed else (None, [])
                    hints = re.findall(r'(?m)^((?:\d{1,2}:)?\d{1,2}:\d{2})\s+(.{1,120})$', fields['description'])[:10] if allowed else []
                    item = {'video_id': video, 'url': 'https://www.youtube.com/watch?v='+video, **fields,
                        'discovered_from': origins[video], 'fetched_at': found.fetched_at, 'freshness': 'fresh',
                        'source': self.metadata.source_kind, 'source_reference': self.metadata.source_reference,
                        'fit': fit, 'matched_terms': terms, 'ranking': 'description_overlap_baseline' if allowed else 'not_evaluated_source_policy',
                        'chapter_hints': [{'time': t, 'text': text, 'verification': 'unverified description hint'} for t, text in hints]}
                    if allowed and not fit:
                        omit(video, 'no_description_overlap')
                    else:
                        candidates.append(item)
                for video in origins.keys() - seen:
                    omit(video, 'unavailable_missing_private_deleted_or_inaccessible')
                times['video_metadata'] = found.fetched_at
        if self.metadata.source_kind == 'authored_fixture':
            candidates.sort(key=lambda row: (-(row['fit'] or 0), row['video_id']))
        else:
            order = {video:index for index,video in enumerate(origins)}
            candidates.sort(key=lambda row: order[row['video_id']])
        partial = any(row['status'] not in {'empty_channel', 'no_description_overlap','no_search_results'} for row in excluded)
        return {'schema': 'video-shortlist/v1', 'source': self.metadata.source_kind,
                **({'discovery_plan':discovery_plan} if discovery_plan is not None else {}),
                'source_reference': self.metadata.source_reference, 'inputs': sources,
                'candidates': candidates, 'excluded': excluded, 'coverage': 'partial' if partial else 'complete_for_bounded_inputs',
                'limits': vars(limits), 'usage': stats, 'fetched_at': self.clock(), 'metadata_times': times,
                'observations': observations, 'ranking_policy': 'shortlist-description-overlap/v1' if self.metadata.source_kind == 'authored_fixture' else 'not_evaluated_source_policy',
                'metadata_expires_at': min((row['fetched_at'] for row in observations), default=self.clock()) + 3600,
                'caveat': 'Metadata only. No scene, natural break, rights, viewer intent, advertising inventory or outcome is verified.'}
