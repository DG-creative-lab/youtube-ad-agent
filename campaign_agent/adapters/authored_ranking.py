"""Explicit response fixture using visible request text only; never model quality."""
from io import BytesIO
import json
import re

from campaign_agent.domain.contextual_model_ranking import TOOL


class AuthoredRankingTransport:
    def __init__(self, *, response_filter=None):
        self.requests = []
        self.response_filter = response_filter

    def __call__(self, request, *, timeout):
        wire = json.loads(request.data)
        self.requests.append(wire)
        visible = json.loads(wire['messages'][1]['content'])
        descriptions = {r['video_id']: set(re.findall('[a-z]+', r['description'].lower()))
                        for r in visible['placements']}
        contexts = {c['creative_version']: c['context'] for c in visible['creatives']}
        vocabulary = {'video-editing': {'video', 'editing', 'edit', 'footage', 'timeline', 'cuts'},
                      'audiobook': {'audiobook', 'narrator', 'chapter', 'story', 'novel', 'reading'}}
        scores = [{'cell_id': c['cell_id'],
                   'fit': min(100, 30 * len(descriptions[c['video_id']] & vocabulary[contexts[c['creative_version']]])),
                   'reason': 'Authored vocabulary fixture over visible description, not measured model reasoning.'}
                  for c in visible['candidates']]
        result = {'id': 'gen-authored-ranking-' + str(len(self.requests)), 'model': wire['model'],
                  'usage': {'cost': 0, 'prompt_tokens': 100, 'completion_tokens': 200},
                  'choices': [{'finish_reason': 'tool_calls', 'message': {'tool_calls': [{
                      'id': 'authored-ranking-call', 'type': 'function', 'function': {'name': TOOL,
                          'arguments': json.dumps({'input_id': visible['input_id'], 'scores': scores})}}]}}]}
        if self.response_filter is not None:
            result = self.response_filter(result)
        return BytesIO(json.dumps(result).encode())
