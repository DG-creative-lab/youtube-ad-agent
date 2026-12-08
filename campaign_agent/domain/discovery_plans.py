"""Own brief/query constraints, never claims inferred from returned API metadata."""
import re
from campaign_agent.domain.plain_text import request_text

COUNTRIES = {'uk':'GB','united kingdom':'GB','great britain':'GB','united states':'US','usa':'US',
    'germany':'DE','france':'FR','spain':'ES','canada':'CA','australia':'AU'}
LANGUAGES = {'english':'en','german':'de','french':'fr','spanish':'es','italian':'it','portuguese':'pt'}


def scope_value(value, kind):
    if not isinstance(value,str):raise ValueError('Use an explicit country/language code or any.')
    value=' '.join(value.strip().casefold().split())
    if value in {'','any','none','global'}:return None
    aliases=COUNTRIES if kind=='country' else LANGUAGES
    code=aliases.get(value,value.upper() if kind=='country' else value)
    if not re.fullmatch('[A-Z]{2}' if kind=='country' else r'[a-z]{2}(?:-[A-Za-z]{2,4})?',code):
        raise ValueError('Use a two-letter country or language code, such as GB or en.')
    return code


def explicit_scope(request, current):
    result=dict(current)
    for kind in ('country','language'):
        match=re.search(r'(?i)(?:^|[;.\n]\s*)'+kind+r'\s*[:=]\s*([^;,.\n]+)',request)
        if match:
            result[kind]=scope_value(match[1],kind)
    return result


def plan(brief, options):
    if not isinstance(options,dict) or set(options)!={'query','country','language'}:
        raise ValueError('Supply the exact discovery query/country/language options.')
    task=brief.get('task','').strip()
    if not task:raise ValueError('Save a product task before discovery.')
    constraints=brief.get('constraints',{}).get('discovery',{})
    query=options['query']
    if query is None:
        task=re.sub(r'(?i)\b(?:country|language)\s*[:=]\s*[^;,.\n]+','',task)
        task=re.sub(r'(?i)\b[0-9]+\s*[- ]?\s*(?:seconds?|secs?)\b','',task)
        words=[w for w in re.findall(r'[\w-]+',task.casefold()) if w not in
            {'a','an','the','and','or','to','for','of','in','on','with','our','we','let','viewers','can','use','it','this','promote','product','tool','generate','play','help'}]
        query=' '.join(words)[:180].strip()
        if 'tutorial' not in words:query+=' tutorial'
    if not isinstance(query,str) or not 1<=len(query.strip())<=200 or any(ord(c)<32 for c in query):
        raise ValueError('Use a plain discovery query within 200 characters.')
    request_text(query)
    scope={kind:scope_value(options[kind],kind) if options[kind] is not None else constraints.get(kind) for kind in ('country','language')}
    return dict(schema='video-discovery-plan/v1',query=query.strip(),**scope,
        query_source='brief_task_baseline' if options['query'] is None else 'explicit_request',
        ordering='YouTube search relevance; not verified task fit',max_results=10,
        caveat='Country controls availability; language is a relevance preference. Neither establishes viewer location, language or intent.')


def request_options(request, options):
    if not isinstance(options,dict) or set(options)!={'query','country','language'}:
        raise ValueError('Supply the exact discovery options.')
    result=dict(options)
    scope=explicit_scope(request,{})
    for kind in ('country','language'):
        if result[kind] is None and kind in scope:result[kind]=scope[kind] or 'any'
    query=re.match(r'(?i)^(?:(?:please|can you|could you|would you|help me)\s+)*(?:find|discover|search(?: for)?)\s+(?:(?:some|relevant|suitable|appropriate)\s+)*videos?\s*(?::|about\b)\s*([^;\n]+)',request.strip())
    if result['query'] is None and query:result['query']=query[1].strip()
    return result
