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

    def enable_video(self):
        model='google/gemini-3.7-flash'
        self.metadata.rows[0].update(id=model,name='Authored Gemini video model',architecture={'input_modalities':['text','video'],'output_modalities':['text']})
        self.metadata.endpoint.update(model_id=model,tag='google-ai-studio',provider_name='Google AI Studio',
            context_length=1048576,max_completion_tokens=65536,max_prompt_tokens=None,service_tier=None,status=0)
        # Authored reconstruction of the public AI Studio rates, checked 10 Dec 2026.
        # https://openrouter.ai/api/v1/models/google/gemini-3.7-flash/endpoints
        self.metadata.endpoint['pricing']={'prompt':'0.00000075','completion':'0.00000375',
            'image':'0.00000075','audio':'0.00000075','input_audio_cache':'0.000000075',
            'web_search':'0.014','internal_reasoning':'0.00000375','input_cache_read':'0.000000075',
            'input_cache_write':'0.0000000416666666666667','discount':0.5}
        self.metadata.endpoint['supported_parameters'].append('max_tokens')
        self.metadata.endpoints=lambda credential,selected:[self.metadata.endpoint] if selected==model else []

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
        if context.get('contract') == 'agent-video-discovery/v1':
            proposal={'query':context['discovery_options'].get('query') or 'narration timing video editing tutorial',
                      'context':'Video editing narration workflow',
                      'reason':'The saved task requires fitting narration to a clip.',
                      'evidence':[{'source':'brief','quote':context['brief']['task']}]}
            tool,arguments=getattr(self,'discovery_reply',('discover_videos',{'proposal':proposal}))
        elif context.get('contract') == 'youtube-url-scene-assessment/v1':
            tool,arguments='save_scene_assessment',{'proposal':{'status':'proposed','scenes':[
                {'task_fit':'match','interruption':'proposed_break','currency':'unknown','reason':'task_demonstrated','start_ms':4000,'end_ms':16000},
                {'task_fit':'partial','interruption':'unknown','currency':'unknown','reason':'insufficient_evidence','start_ms':20000,'end_ms':25000}]}}
        elif context.get('contract') == 'scene-assessment/v2':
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
        if getattr(self,'forced_tool',None):tool,arguments=self.forced_tool
        data = {'id': 'gen-authored-brief-' + str(len(self.calls)), 'model': body['model'], 'provider':'Google AI Studio',
                'usage': {'cost': 0, 'prompt_tokens': 100, 'completion_tokens': 100},
                'choices': [{'finish_reason': 'tool_calls', 'message': {'tool_calls': [{
                    'id': 'call-authored-' + str(len(self.calls)), 'type': 'function',
                    'function': {'name': tool, 'arguments': json.dumps(arguments)}}]}}]}
        return io.BytesIO(json.dumps(data).encode())
