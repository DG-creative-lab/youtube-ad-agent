"""Versioned own-data discovery proposals; never interprets returned API metadata."""
from copy import deepcopy
import re
from .briefs import evidence_sources, PROPOSAL_SCHEMA
from .plain_text import request_text
from .discovery_plans import plan

CONTRACT='agent-video-discovery/v1'
PROPOSAL={'type':'object','additionalProperties':False,'properties':{
    'query':{'type':'string','minLength':1,'maxLength':200},
    'context':{'type':'string','minLength':1,'maxLength':240},
    'reason':{'type':'string','minLength':1,'maxLength':400},
    'evidence':deepcopy(PROPOSAL_SCHEMA['properties']['evidence'])},
    'required':['query','context','reason','evidence']}


def requested(text):
    return bool(re.match(r'(?i)^(?:(?:please|can you|could you|would you|help me)\s+)*(?:find|discover|search(?: for)?)\s+(?:(?:some|relevant|suitable|appropriate)\s+)*videos?\b',request_text(text)))


def binding(value):
    if not isinstance(value,dict) or set(value)!={'contract','source','metadata_authorization','options'} or value['contract']!=CONTRACT:
        raise ValueError('Use the versioned agent discovery scope.')
    if value['source'] not in ('authored_fixture','youtube_api'):
        raise ValueError('Choose an explicit discovery source.')
    auth=value['metadata_authorization']
    if (value['source']=='authored_fixture' and auth is not None or value['source']=='youtube_api' and
            (not isinstance(auth,str) or not re.fullmatch('[0-9a-f]{64}',auth))):
        raise ValueError('Bind live discovery to its current configuration.')
    options=value['options']
    if not isinstance(options,dict) or set(options)!={'query','country','language'}:
        raise ValueError('Use the exact query, country and language options.')
    for item in options.values():
        if item is not None and (not isinstance(item,str) or len(request_text(item))>200):
            raise ValueError('Use bounded discovery options.')
    return deepcopy(value)


def proposal(value, brief, request, knowledge, grant):
    if not isinstance(value,dict) or set(value)!=set(PROPOSAL['required']):
        raise ValueError('Use the declared discovery proposal fields.')
    for key,limit in (('query',200),('context',240),('reason',400)):
        if len(request_text(value[key]))>limit:
            raise ValueError('Keep discovery proposals within their limits.')
    if 'http://' in value['query'].casefold() or 'https://' in value['query'].casefold():
        raise ValueError('Propose search terms, not invented video URLs.')
    sources=evidence_sources(brief,request,knowledge)
    evidence=value['evidence']
    if not isinstance(evidence,list) or not 1<=len(evidence)<=6:
        raise ValueError('Cite supporting brief or reviewed Knowledge.')
    for item in evidence:
        if (not isinstance(item,dict) or set(item)!={'source','quote'} or not isinstance(item['source'],str)
                or item['source'] not in sources or not isinstance(item['quote'],str) or not item['quote'].strip()
                or len(item['quote'])>300 or item['quote'] not in sources[item['source']]):
            raise ValueError('Cite exact text from this request, brief or reviewed Knowledge version.')
    options=grant['options']
    if options['query'] is not None and value['query'].strip()!=options['query'].strip():
        raise ValueError('Respect the explicit query override.')
    search=plan(brief,{**options,'query':value['query'].strip()})
    search['query_source']='agent_proposal'
    return {'contract':CONTRACT,'query':search['query'],'context':value['context'].strip(),
            'reason':value['reason'].strip(),'evidence':deepcopy(evidence),'search':search}
