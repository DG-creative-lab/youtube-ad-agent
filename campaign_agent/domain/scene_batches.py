"""Finite batch mandates and money bounds; no provider or metadata effects."""
import re
from .plain_text import request_text
from .fingerprints import package_fingerprint

CONTRACT='youtube-analysis-batch/v1'
MODEL='google/gemini-3.7-flash'

def identifier(value):
    if not isinstance(value,str) or not re.fullmatch('[0-9a-f]{32}',value):
        raise ValueError('Use an original scoped operation identity.')
    return value

def cents(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-4](?:\.[0-9]{1,2})?',value):
        raise ValueError('Use a total allowance between US$0 and US$4, with at most two decimal places.')
    whole,_,fraction=value.partition('.')
    amount=int(whole)*100+int((fraction+'00')[:2])
    if amount>400:raise ValueError('The total batch allowance is at most US$4.')
    return amount

def dollars(value):return str(value//100)+'.'+str(value%100).zfill(2)

def command(value):
    common={'action','operation_id','store_id','revision'}
    extra={'plan':{'shortlist_id','max_candidates'},
           'authorize':{'batch_id','permission_reference','max_total_usd','provider_selection_id'},
           'advance':{'batch_id','entry_id'},'cancel':{'batch_id'}}
    if (not isinstance(value,dict) or value.get('action') not in extra or set(value)!=common|extra[value['action']]
            or not isinstance(value['store_id'],str) or type(value['revision']) is not int or value['revision']<1):
        raise ValueError('Use the exact batch command and original store/revision.')
    identifier(value['operation_id'])
    if value['action']=='plan':
        identifier(value['shortlist_id'])
        if type(value['max_candidates']) is not int or not 1<=value['max_candidates']<=3:
            raise ValueError('Select between one and three candidates.')
    else:identifier(value['batch_id'])
    if value['action']=='authorize':
        if len(request_text(value['permission_reference']))>400:raise ValueError('Keep the source-use attestation within 400 characters.')
        cents(value['max_total_usd'])
        if not isinstance(value['provider_selection_id'],str) or not re.fullmatch('[0-9a-f]{64}',value['provider_selection_id']):
            raise ValueError('Choose the qualified Gemini URL selection.')
    if value['action']=='advance':identifier(value['entry_id'])
    return value

def child(batch,index,kind):return package_fingerprint([CONTRACT,batch,index,kind])[:32]
