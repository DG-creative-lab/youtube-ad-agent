"""Bounded deterministic relevance proposals, independent of allocation and effects."""
import re

from campaign_agent.domain.fingerprints import package_fingerprint
from campaign_agent.domain.placements import VIDEO_ID
from campaign_agent.domain.qualified_actions import qualified_action_contract


RANKING_VERSION = 'contextual-relevance-rules/v1'
MAX_CATALOG_ROWS = 200
MAX_CREATIVES = 2


def description_overlap(description, context):
    """Shared rules baseline for independently permitted text, never intent evidence."""
    words = set(re.findall(r'[a-z0-9]+', description.casefold()))
    terms = set(re.findall(r'[a-z0-9]+', context.casefold()))
    matched = sorted(words & terms)
    return min(100, 25 * len(matched)), matched


def contextual_input(*, scope, campaign, catalog_id, catalog_rows, package):
    if (not isinstance(catalog_rows, list) or not 1 <= len(catalog_rows) <= MAX_CATALOG_ROWS
            or not 1 <= len(package['groups']) <= MAX_CREATIVES):
        raise ValueError('Rank a nonempty catalog of at most 200 rows against one or two campaign creatives.')
    placements, seen = [], set()
    for row in catalog_rows:
        if (type(row) is not dict or set(row) != {'video_id', 'description', 'source', 'source_reference'}
                or any(type(row[key]) is not str or not row[key].strip() for key in row)
                or not VIDEO_ID.fullmatch(row['video_id']) or row['video_id'] in seen
                or row['source'] not in {'synthetic', 'creator_supplied', 'licensed'}
                or len(row['description']) > 3000 or len(row['source_reference']) > 500):
            raise ValueError('Use unique permitted catalog rows with independent source references.')
        seen.add(row['video_id'])
        placements.append(dict(row))
    creatives = []
    for group in package['groups']:
        content = group['content']
        hashes = [content['preview_sha256'], *(take['sha256'] for take in content['takes'])]
        if not hashes or any(type(h) is not str or not re.fullmatch(r'[0-9a-f]{64}', h) for h in hashes):
            raise ValueError('Current creative preview and comparison media must be available.')
        creatives.append({'context': group['context'], 'context_title': group['title'],
                          'creative_version': group['creative_version'],
                          'comparison_version': group['comparison_version'],
                          'content_fingerprint': package_fingerprint(content), 'asset_digests': sorted(set(hashes))})
    if len({c['creative_version'] for c in creatives}) != len(creatives):
        raise ValueError('Use distinct current campaign creative versions.')
    frozen = {'schema': 'contextual-ranking-input/v1', 'scope': dict(scope),
              'campaign_id': campaign['campaign_id'], 'campaign_revision': campaign['revision'],
              'campaign_fingerprint': package_fingerprint(campaign),
              'package_fingerprint': package_fingerprint(package), 'catalog_id': catalog_id,
              'catalog_fingerprint': package_fingerprint(catalog_rows),
              'placements': sorted(placements, key=lambda r: r['video_id']),
              'creatives': sorted(creatives, key=lambda c: c['creative_version'])}
    return {**frozen, 'id': 'contextual_input_' + package_fingerprint(frozen)}


def rank_contextual_input(frozen):
    if frozen['id'] != 'contextual_input_' + package_fingerprint({k: v for k, v in frozen.items() if k != 'id'}):
        raise ValueError('The contextual ranking inputs changed.')
    pairs = []
    for placement in frozen['placements']:
        for creative in frozen['creatives']:
            fit, matched = description_overlap(placement['description'], creative['context'] + ' ' + creative['context_title'])
            identity = {'input_id': frozen['id'], 'video_id': placement['video_id'],
                        'creative_version': creative['creative_version']}
            pairs.append({**identity, 'id': 'contextual_pair_' + package_fingerprint(identity),
                          'context': creative['context'], 'source': placement['source'],
                          'source_reference': placement['source_reference'], 'fit': fit,
                          'reason': ('Context terms: ' + ', '.join(matched) if matched else 'No context-term overlap')
                                    + '. Text relevance only; not a conversion probability.'})
    pairs.sort(key=lambda p: (-p['fit'], p['id']))
    result = {'schema': 'contextual-ranking/v1', 'policy': RANKING_VERSION, 'input': frozen,
              'pairs': pairs, 'mode': 'offline_deterministic_rules', 'authority': 'none',
              'approval': 'not_granted', 'provider_effects': 0, 'participant_support': 0,
              'qualified_action_contract': qualified_action_contract(),
              'limitations': ['Catalog candidates are not verified advertising inventory.',
                             'Scores compare catalog text with context terms, not video semantics or response likelihood.',
                             'Current comparison creatives are ranked; no generated-task destination is installed.',
                             'No allocation, draft, approval, generation or advertising effect is performed.']}
    return {**result, 'id': 'contextual_ranking_' + package_fingerprint(result)}
