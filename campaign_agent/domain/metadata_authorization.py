"""Configured metadata scope and ceilings, not proof of a Google project identity."""
import re


class MetadataAccessError(RuntimeError):
    def __init__(self, code):
        self.code = code if code in {'configuration_unavailable','authorization_changed','authorization_expired',
            'campaign_not_authorized','quota_unavailable','quota_exhausted','operation_conflict',
            'operation_running','recovery_unavailable','metadata_forgotten','metadata_expired','search_not_authorized'} else 'configuration_unavailable'
        super().__init__(self.code)

SCHEMA = 'youtube-metadata-access/v1'
FIELDS = {'schema','project_reference','source_store_id','campaign_ids','issued_at','expires_at',
          'max_requests','max_units_24h','key_file','ledger_file','ledger_identity'}


def configuration(value):
    if not isinstance(value, dict) or not (set(value)==FIELDS and value['schema']==SCHEMA or
            set(value)==FIELDS|{'max_searches_24h'} and value['schema']=='youtube-metadata-access/v2'):
        raise MetadataAccessError('configuration_unavailable')
    if 'max_searches_24h' in value and (type(value['max_searches_24h']) is not int or not 0<=value['max_searches_24h']<=20):
        raise MetadataAccessError('configuration_unavailable')
    if (not isinstance(value['project_reference'], str) or not re.fullmatch('[a-z][a-z0-9-]{5,62}', value['project_reference'])
            or not isinstance(value['source_store_id'], str) or not re.fullmatch('[0-9a-f]{64}', value['source_store_id'])
            or not isinstance(value['campaign_ids'], list) or not 1 <= len(value['campaign_ids']) <= 20
            or any(not isinstance(x, str) or not re.fullmatch('campaign-[0-9a-f]{32}', x) for x in value['campaign_ids'])
            or len(set(value['campaign_ids'])) != len(value['campaign_ids'])
            or type(value['issued_at']) not in (int,float) or type(value['expires_at']) not in (int,float)
            or not 0 < value['issued_at'] < value['expires_at'] <= value['issued_at'] + 86400
            or type(value['max_requests']) is not int or not 1 <= value['max_requests'] <= 12
            or type(value['max_units_24h']) is not int or not 1 <= value['max_units_24h'] <= 1000
            or not isinstance(value['ledger_identity'], str) or not re.fullmatch('[0-9a-f]{32}', value['ledger_identity'])
            or any(not isinstance(value[x], str) or not value[x].startswith('/') or len(value[x]) > 1000 for x in ('key_file','ledger_file'))
            or value['key_file'] == value['ledger_file']):
        raise MetadataAccessError('configuration_unavailable')
    return dict(value, campaign_ids=sorted(value['campaign_ids']))
