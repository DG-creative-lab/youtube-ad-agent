"""Authored tool responses for transport/recovery checks, never model-quality evidence."""
import io
import json
import re
from dataclasses import replace

from campaign_agent.adapters.fixture_access import AuthoredProviderMetadata
from campaign_agent.application.catalogue_policy import endpoint_fingerprint


class BriefProvider:
    def __init__(self):
        self.metadata = AuthoredProviderMetadata()
        self.calls = []

    def enable_vision(self):
        model='google/gemini-2.5-flash'
        self.metadata.rows[0].update(id=model,name='Authored vision model',architecture={'input_modalities':['text','image'],'output_modalities':['text']})
        self.metadata.endpoint['model_id']=model
        self.metadata.endpoints=lambda credential,selected:[self.metadata.endpoint] if selected==model else []
        self.metadata.profiles=tuple(replace(p,model=model,endpoint_hash=endpoint_fingerprint(self.metadata.endpoint),
            evidence='Authored image fixture; not real model qualification.') for p in self.metadata.profiles)

    def transport(self, request, *, timeout):
        body = json.loads(request.data)
        self.calls.append(body)
        content=body['messages'][1]['content']
        context = json.loads(content if isinstance(content,str) else next(p['text'] for p in content if p['type']=='text'))
        current = None
        for message in body['messages']:
            if message['role'] == 'tool':
                result = json.loads(message['content'])
                if 'brief' in result:
                    current = result['brief']
        if context.get('contract') == 'scene-assessment/v2':
            tool,arguments='save_scene_assessment',{'proposal':{'task_fit':'match','interruption':'proposed_break',
                'currency':'unknown','reason':'task_demonstrated','cue_ids':[c['id'] for c in context['windows']],
                'frame_ids':[f['id'] for f in context['frames']]}}
        elif context.get('contract') == 'scene-assessment/v1':
            tool, arguments = 'save_scene_assessment', {'proposal': {
                'task_fit':'match','interruption':'proposed_break','currency':'unknown','reason':'task_demonstrated','cue_ids':['task','break']}}
        elif current is None:
            tool, arguments = 'read_campaign', {}
        elif 'prepare' in context['request'].casefold() and current.get('task'):
            tool, arguments = 'prepare_campaign_handoff', {}
        else:
            sources = context.get('knowledge_context', {}).get('sources', [])
            note = next((r for r in sources if r['kind'] == 'product_note'), None)
            if not current.get('task') and note is None:
                tool, arguments = 'ask_brief_question', {'reason': 'product_task'}
            else:
                duration = re.search(r'\b([1-9][0-9]{0,2}) seconds?\b', context['request'])
                seconds = int(duration[1]) if duration else current.get('constraints', {}).get('clip_seconds', 8)
                evidence = {'source': 'request', 'quote': context['request'][:200]}
                if note is not None and not current.get('task'):
                    evidence = {'source': f"knowledge:{note['id']}:{note['version']}", 'quote': note['text'][:200]}
                tool, arguments = 'save_campaign_brief', {'proposal': {
                    'title': 'Try narration', 'task': current.get('task') or 'Generate and play one narration line for the clip.',
                    'clip_seconds': seconds, 'evidence': [evidence],
                    'assumptions': ['Authored example; no genuine model quality or participant outcome is demonstrated.']}}
        data = {'id': 'gen-authored-brief-' + str(len(self.calls)), 'model': body['model'],
                'usage': {'cost': 0, 'prompt_tokens': 100, 'completion_tokens': 100},
                'choices': [{'finish_reason': 'tool_calls', 'message': {'tool_calls': [{
                    'id': 'call-authored-' + str(len(self.calls)), 'type': 'function',
                    'function': {'name': tool, 'arguments': json.dumps(arguments)}}]}}]}
        return io.BytesIO(json.dumps(data).encode())
