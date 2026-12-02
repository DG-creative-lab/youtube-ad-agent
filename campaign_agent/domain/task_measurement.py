"""Private rehearsal task lineage and complete-cohort rules; no participant authority."""
from dataclasses import dataclass
from re import fullmatch

from campaign_agent.domain.fingerprints import package_fingerprint as digest
from campaign_agent.domain.qualified_actions import (
    WINDOW_MS, GRACE_MS, QUALIFIED_ACTION_VERSION, qualified_action_contract,
    qualified_outcome_projection,
)

MEASUREMENT = 'trusted-task-rehearsal/v1'
TASK = 'generated-voice-sample/v1'
DAY_MS = 86400000
CONTRACT = digest(qualified_action_contract())
FAKE_PROVIDER = {'mode': 'fake', 'provider': 'local-demo-task/v1', 'account': 'local-rehearsal'}
LIMITS = {'link': 1000, 'assignment': 10000, 'job': 10000, 'result': 10000,
          'snapshot': 10000, 'command': 50000}


class MeasurementError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code.replace('_', ' '))


def check(condition, code):
    if not condition:
        raise MeasurementError(code)


def fields(value, expected):
    check(type(value) is dict and set(value) == set(expected), 'invalid_measurement_fields')


def identity(value):
    check(type(value) is str and fullmatch(r'[A-Za-z0-9_-]{1,200}', value), 'invalid_measurement_identity')
    return value


def timestamp(value):
    check(type(value) is int and 0 <= value < 2**53, 'invalid_measurement_time')
    return value


def sha256(value):
    check(type(value) is str and fullmatch(r'[0-9a-f]{64}', value), 'invalid_measurement_digest')
    return value


@dataclass(frozen=True)
class MeasurementScope:
    client_id: str
    brand_id: str
    workspace_id: str
    installation_id: str
    campaign_id: str

    def __post_init__(self):
        for value in vars(self).values():
            identity(value)

    @property
    def key(self):
        return tuple(vars(self).values())


def binding_for(scope, ranking, video_id, creative_version):
    check(ranking['input']['scope'] == {'client_id': scope.client_id, 'brand_id': scope.brand_id}
          and ranking['input']['campaign_id'] == scope.campaign_id, 'measurement_source_scope_changed')
    check(all(r['source'] == 'synthetic' for r in ranking['input']['placements']),
          'rehearsal_requires_authored_catalog')
    cells = [r for r in ranking['pairs'] if r['video_id'] == video_id
             and r['creative_version'] == creative_version]
    check(len(cells) == 1, 'measurement_cell_unavailable')
    cell = cells[0]
    creative = next(c for c in ranking['input']['creatives'] if c['creative_version'] == creative_version)
    result = {**vars(scope), 'catalog_id': ranking['input']['catalog_id'],
              'campaign_revision': ranking['input']['campaign_revision'],
              'native_input_id': ranking['input']['id'], 'cell_id': cell['id'],
              'video_id': video_id, 'creative_version': creative_version,
              'comparison_version': creative['comparison_version'], 'asset_digests': creative['asset_digests'],
              'contract_sha256': CONTRACT, 'reward_version': QUALIFIED_ACTION_VERSION,
              'measurement_version': MEASUREMENT, 'task_version': TASK, 'source': 'rehearsal'}
    return result | {'decision_id': 'rehearsal_decision_' + digest(result)}


def cohort_id(binding, day):
    timestamp(day)
    check(day % DAY_MS == 0, 'invalid_measurement_day')
    return 'taskc_' + digest({'binding': binding, 'day_start_ms': day})


def verified_result(job, result, output, now, dispatched_at):
    fields(result, {'job_id', 'receipt_id', 'status', 'occurred_at_ms', 'content'})
    identity(result['receipt_id'])
    occurred = timestamp(result['occurred_at_ms'])
    check(result['job_id'] == job['id'], 'provider_job_mismatch')
    check(job['requested_at_ms'] <= occurred <= now, 'provider_time_mismatch')
    check(type(result['status']) is str and result['status'] in {'succeeded', 'failed', 'unknown'},
          'invalid_provider_status')
    status = result['status']
    check(status == 'unknown' or occurred >= dispatched_at, 'provider_time_mismatch')
    reason = {'succeeded': 'output_verified', 'failed': 'provider_reported_failure',
              'unknown': 'provider_outcome_unknown'}[status]
    if status == 'succeeded' and output is None:
        status, reason = 'unknown', 'output_unverified'
    if output is not None:
        fields(output, {'sha256', 'format', 'duration_ms', 'verifier'})
        sha256(output['sha256'])
        check(output['format'] == 'wav' and output['verifier'] == 'bounded-wav-parser/v1'
              and type(output['duration_ms']) is int and 0 < output['duration_ms'] <= 30000,
              'invalid_verified_output')
    return {'job_id': job['id'], 'provider_receipt_id': result['receipt_id'], 'status': status,
            'reason_code': reason, 'occurred_at_ms': occurred, 'observed_at_ms': now,
            'output': output if status == 'succeeded' else None}


def cohort_snapshot(binding, day, assignments, jobs, observations, cutoff, *, correction=False):
    timestamp(cutoff)
    cohort = cohort_id(binding, day)
    check(cutoff >= day + DAY_MS + WINDOW_MS + GRACE_MS, 'measurement_day_not_mature')
    counts, evidence = {'S': 0, 'F': 0, 'U': 0, 'N': len(assignments)}, []
    for assignment in sorted(assignments, key=lambda a: a['id']):
        check(assignment['binding'] == binding and day <= assignment['assigned_at_ms'] < day + DAY_MS,
              'measurement_cohort_mismatch')
        job = jobs.get(assignment['id'])
        deadline = assignment['assigned_at_ms'] + WINDOW_MS + GRACE_MS
        observed = sorted([r for r in observations if job and r['job_id'] == job['id']
                           and r['observed_at_ms'] <= cutoff
                           and (correction or r['observed_at_ms'] <= deadline)],
                          key=lambda r: r['observed_at_ms'])
        result = observed[-1] if observed else None
        outcome = 'F' if job is None else 'U'
        if result and result['status'] != 'unknown':
            outcome = ('S' if result['status'] == 'succeeded'
                       and result['occurred_at_ms'] <= assignment['assigned_at_ms'] + WINDOW_MS else 'F')
        counts[outcome] += 1
        evidence.append({'assignment_id': assignment['id'], 'binding': assignment['binding'],
                         'outcome': outcome, 'observation_deadline_ms': deadline,
                         'job_id': job['id'] if job else None, 'result': result})
    projected = qualified_outcome_projection(successes=counts['S'], failures=counts['F'],
        unknown=counts['U'], population=counts['N'], mature=True,
        manifest_complete=True, coverage_complete=counts['U'] == 0)
    return {'schema': 'trusted-task-snapshot/v1', 'cohort_id': cohort, 'binding': binding,
            'day_start_ms': day, 'cutoff_ms': cutoff, 'source': 'rehearsal',
            'manifest_complete': True, 'coverage_basis': 'closed_native_fake_provider_journal',
            'coverage_complete': counts['U'] == 0, 'counts': counts, 'immature': 0,
            'rehearsal_rate': projected['point_rate'],
            'missing_outcome_bounds': projected['missing_outcome_bounds'],
            'participant_support': 0, 'participant_rate': None, 'posterior_update': None,
            'acquisition_efficiency': None, 'evidence': evidence,
            'limitations': ['Fake provider rehearsal, not participant or unique-person evidence.',
                            'No real generation, exposure, spend or causal lift is measured.']}
