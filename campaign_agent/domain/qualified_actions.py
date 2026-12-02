"""A separate product-task outcome protocol; no collection or evidence authority."""
from campaign_agent.domain.fingerprints import package_fingerprint


QUALIFIED_ACTION_VERSION = 'qualified-demo-action/v1'
WINDOW_MS = 30 * 60 * 1000
GRACE_MS = 5 * 60 * 1000


def qualified_action_contract():
    return {
        'schema': QUALIFIED_ACTION_VERSION,
        'task': 'generated-voice-sample/v1',
        'status': 'specified_not_installed',
        'assignment_unit': 'server_assigned_attributable_arrival_not_unique_person',
        'positive_requires': ['explicit_user_request', 'bound_assignment_and_job',
                              'server_verified_playable_output', 'exact_asset_digest',
                              'trusted_occurrence_within_window'],
        'not_success': ['page_arrival', 'generate_click', 'client_success_flag',
                        'prerecorded_playback', 'recording_preference'],
        'observation_window_ms': WINDOW_MS,
        'ingestion_grace_ms': GRACE_MS,
        'maximum_successes_per_assignment': 1,
        'provider_receipt_reuse': 'forbidden_across_jobs_and_assignments',
        'unknown': 'uncertain_effect_or_incomplete_tracking_is_not_failure',
        'point_rate_requires': ['mature', 'complete_manifest', 'complete_coverage',
                                'positive_population', 'zero_unknowns'],
        'missing_outcome_bounds': '[S/N,(S+U)/N]_only_for_known_mature_nonempty_manifest',
        'posterior_update': 'complete_mature_nonempty_participant_cohort_only_once',
        'separate_sources': ['participant', 'staff', 'rehearsal', 'fixture', 'unknown'],
        'late_evidence': 'explicit_new_snapshot_or_correction_never_rewrite_history',
        'instruction_beta_v1': 'unchanged_separate_protocol',
        'exposure_cost_and_causal_lift': 'unavailable_without_separate_compatible_evidence',
        'participant_collection': False,
        'generation_installed': False,
    }


def validate_qualified_action_contract(value):
    if type(value) is not dict or package_fingerprint(value) != package_fingerprint(qualified_action_contract()):
        raise ValueError('Use the exact qualified-demo-action/v1 contract; changed semantics need a new version.')
    return package_fingerprint(value)


def qualified_outcome_projection(*, successes, failures, unknown, population,
                                 mature, manifest_complete, coverage_complete):
    """Project hypothetical trusted counts. This neither verifies nor persists outcomes."""
    counts = (successes, failures, unknown, population)
    flags = (mature, manifest_complete, coverage_complete)
    if (any(type(n) is not int or not 0 <= n < 2**53 for n in counts)
            or sum(counts[:3]) != population or any(type(flag) is not bool for flag in flags)
            or (coverage_complete and unknown)):
        raise ValueError('Use coherent integer S/F/U/N counts and explicit coverage/maturity flags.')
    known = mature and manifest_complete and population > 0
    complete = known and coverage_complete and unknown == 0
    return {'protocol': QUALIFIED_ACTION_VERSION, 'S': successes, 'F': failures,
            'U': unknown, 'N': population if manifest_complete else None,
            'point_rate': successes / population if complete else None,
            'missing_outcome_bounds': [successes / population, (successes + unknown) / population]
                if known else None,
            'cohort_complete': complete, 'evidence_authority': 'none_projection_only',
            'posterior_update': None, 'participant_support': 0}
