"""Separate, full-context reservation for one Gemini AI Studio public-URL scan."""
from decimal import Decimal, ROUND_CEILING, localcontext
import re

from .catalogue_policy import price, decimal_text, endpoint_fingerprint
from campaign_agent.ports.inference import ProviderError

MODEL = 'google/gemini-3.7-flash'
PROFILE = 'youtube-video/full-context-v1'
ROUTE = 'google-ai-studio'


def endpoint_price(value, *, discount=False):
    """Round bounded external decimals upward into the existing ledger grammar."""
    if discount and type(value) in (int,float):
        value=str(value)
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{1,12}(?:\.[0-9]{1,64})?',value):
        raise ProviderError('route_unqualified')
    with localcontext() as context:
        context.prec=80
        amount=Decimal(value)
        if discount and amount>1:
            raise ProviderError('route_unqualified')
        # Preserve existing admitted settings when the old grammar already fits.
        rounded=(amount if amount.as_tuple().exponent>=-18 else
                 amount.quantize(Decimal('0.000000000000000001'),rounding=ROUND_CEILING))
    # Billable fields remain decimal strings. Discount is validated metadata;
    # maximum_cost deliberately gives it no credit in the full-context reserve.
    return decimal_text(price(decimal_text(rounded)))


def select_video_endpoint(model, endpoints, now, *, previous=None):
    if model != MODEL or not isinstance(endpoints,list) or len(endpoints)>100:
        raise ProviderError('route_unqualified')
    if previous is not None and previous['charging_profile_expires_at']<=now:
        raise ProviderError('selection_stale')
    for e in endpoints:
        if (not isinstance(e,dict) or e.get('model_id')!=model or e.get('tag')!=ROUTE
                or e.get('provider_name')!='Google AI Studio' or e.get('service_tier') is not None
                or e.get('status',0)!=0):
            continue
        params=e.get('supported_parameters',[])
        if not isinstance(params,list) or not {'tools','tool_choice','max_tokens'}<=set(params) or e.get('supports_tool_choice',{}).get('required') is not True:
            continue
        context=e.get('context_length');prompt=e.get('max_prompt_tokens')
        if type(context) is not int or not 512<context<=2000000 or prompt is not None and (type(prompt) is not int or prompt<=0):
            continue
        if e.get('max_completion_tokens') is not None and (type(e['max_completion_tokens']) is not int or e['max_completion_tokens']<512):
            continue
        rates=e.get('pricing')
        allowed={'prompt','completion','request','image','audio','input_audio_cache','web_search',
            'internal_reasoning','input_cache_read','input_cache_write','input_cache_write_1h','discount'}
        if not isinstance(rates,dict) or not {'prompt','completion'}<=rates.keys() or set(rates)-allowed:
            continue
        try:
            normalized={k:endpoint_price(v,discount=k=='discount') for k,v in rates.items()}
            if (any(price(normalized.get(k,'0'))>price(normalized['prompt']) for k in ('image','audio','input_audio_cache'))
                    or price(normalized.get('internal_reasoning','0'))>price(normalized['completion'])):
                continue
        except ProviderError:
            continue
        selected={'model':model,'profile':'youtube_video','charging_profile':PROFILE,
            'endpoint_hash':endpoint_fingerprint(e),
            'charging_profile_expires_at':previous['charging_profile_expires_at'] if previous else now+3600,
            'max_calls':1,'max_input_tokens':min(context-512,prompt or context-512),'max_output_tokens':512,
            'output_cap_parameter':'max_tokens','max_request_bytes':32000,'prices':normalized,
            'policy_version':'openrouter-session/v1','privacy':'no_training_safety_retention_may_apply',
            'youtube_video':{'version':PROFILE,'model_context_reserved':True,'requested_processing':'static','actual_processing':'unverified'},
            'routing':{'only':[ROUTE],'order':[ROUTE],'allow_fallbacks':False,'require_parameters':True,
                'data_collection':'deny','max_price':{'prompt':decimal_text(price(normalized['prompt'])*1000000),
                    'completion':decimal_text(price(normalized['completion'])*1000000),'request':normalized.get('request','0')}}}
        if previous and any(previous.get(k)!=v for k,v in selected.items()):
            raise ProviderError('selection_stale')
        return selected
    raise ProviderError('route_unqualified')


def video_input_allowance(settings, body, encoded_length):
    parts=[p for m in body.get('messages',[]) if type(m.get('content')) is list for p in m['content'] if p.get('type')=='video_url']
    if not parts:
        if settings.get('profile')=='youtube_video': raise ProviderError('route_unqualified')
        return None
    if (settings.get('profile')!='youtube_video' or settings.get('charging_profile')!=PROFILE or len(parts)!=1
            or settings.get('routing',{}).get('only')!=[ROUTE] or settings.get('model')!=MODEL
            or set(parts[0])!={'type','video_url'} or type(parts[0]['video_url']) is not dict
            or set(parts[0]['video_url'])!={'url','processing'} or parts[0]['video_url']['processing']!='static'):
        raise ProviderError('route_unqualified')
    import re
    if not re.fullmatch(r'https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}',parts[0]['video_url']['url']):
        raise ProviderError('route_unqualified')
    if encoded_length>32000: raise ProviderError('route_unqualified')
    # The URL's encoded length, duration and requested mode are not upstream token bounds.
    # Reserve the endpoint's entire advertised input ceiling; no prompt-only clipping assumption.
    return settings['max_input_tokens']
