"""Small fictional catalog in the official wire shape; never a live observation."""
from copy import deepcopy
from campaign_agent.ports.video_metadata import MetadataUnavailable

CHANNEL = 'UC' + 'A' * 22
VIDEOS = {
    'demoEdit001': {'id': 'demoEdit001', 'snippet': {'title': 'Authored example: fit narration to a clip',
        'description': 'Edit video narration and voice timing.\n0:00 Timeline\n0:32 Fit narration to the clip',
        'channelId': CHANNEL, 'channelTitle': 'Authored editing channel', 'publishedAt': '2026-01-01T00:00:00Z'},
        'contentDetails': {'duration': 'PT3M20S'}, 'status': {'privacyStatus': 'public'}},
    'demoEdit002': {'id': 'demoEdit002', 'snippet': {'title': 'Authored example: sound for a video edit',
        'description': 'Video editing: record voice and play narration with a short clip.',
        'channelId': CHANNEL, 'channelTitle': 'Authored editing channel', 'publishedAt': '2026-01-02T00:00:00Z'},
        'contentDetails': {'duration': 'PT4M'}, 'status': {'privacyStatus': 'public'}},
    'demoBake001': {'id': 'demoBake001', 'snippet': {'title': 'Authored example: baking bread',
        'description': 'Mix flour and water. Bake a loaf.', 'channelId': CHANNEL,
        'channelTitle': 'Authored editing channel', 'publishedAt': '2026-01-03T00:00:00Z'},
        'contentDetails': {'duration': 'PT5M'}, 'status': {'privacyStatus': 'public'}},
}


class AuthoredVideoMetadata:
    source_kind = 'authored_fixture'
    source_reference = 'Owned authored Stage 2 fixture v1; fictional metadata and identities'

    def fetch(self, resource, parameters, *, timeout):
        if resource=='search':
            return {'items':[{'id':{'videoId':x}} for x in ('demoEdit001','demoEdit002')][:parameters['maxResults']]}
        if resource == 'videos':
            return {'items': [deepcopy(VIDEOS[x]) for x in parameters['id'].split(',') if x in VIDEOS]}
        if resource == 'channels':
            found = parameters.get('id') == CHANNEL or parameters.get('forHandle', '').casefold() == '@authored-editing'
            return {'items': [{'id': CHANNEL, 'snippet': {'title': 'Authored editing channel'},
                'contentDetails': {'relatedPlaylists': {'uploads': 'UU'+'A'*22}}}] if found else []}
        if resource == 'playlistItems':
            if parameters['playlistId'] != 'UU'+'A'*22:
                return {'items': []}
            ids = ['demoEdit001', 'demoEdit002'] if not parameters.get('pageToken') else ['demoEdit002', 'demoBake001']
            return {'items': [{'contentDetails': {'videoId': x}} for x in ids],
                    **({'nextPageToken': 'second'} if not parameters.get('pageToken') else {})}
        raise MetadataUnavailable('unavailable')
