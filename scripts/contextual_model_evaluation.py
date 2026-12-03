"""Offline #142 implementation behind the existing capability-evaluation CLI."""
from contextlib import contextmanager
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from time import time
from uuid import uuid4

from campaign_agent.adapters.authored_ranking import AuthoredRankingTransport
from campaign_agent.adapters.fixture_access import AuthoredProviderMetadata
from campaign_agent.bootstrap.contextual_evaluation import create_contextual_evaluation
from campaign_agent.bootstrap.runtime import create_runtime, create_provider_sessions
from campaign_agent.domain.contextual_model_ranking import PROMPT, ranking_request, ranking_response
from campaign_agent.domain.contextual_ranking import rank_contextual_input
from campaign_agent.domain.fingerprints import package_fingerprint
from campaign_agent.application.catalogue_policy import fingerprint
from campaign_agent.foreground_inference import ForegroundInference
from campaign_agent.provider_sessions import ProviderContext
from campaign_agent.ports.inference import model_id
from scripts.capability_grading import digest, contextual_relevance_grade
from scripts.evaluate_agent_behavior import unique_fields
from scripts.evaluate_demo_release import offline_guard
from scripts.evaluation_artifacts import private_directory, checkpoint, write_new
from scripts.evaluate_youtube_contextual import source_state, task_result
from scripts.youtube_contextual_fixture import seed_native_campaign

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'examples/contextual-model-ranking.v1.json'
CORPUS_SHA256 = '653a4c558e05cbca3eab5cdd83bf75431c6064b3b5d9e2c531bd1c9b1dbb4d59'
IMPORTED_SOURCE = source_state()
FIXTURE_MODEL = 'fixture/tool-model'


def read_json(path):
    return json.loads(Path(path).read_text(), object_pairs_hook=unique_fields)


def load_corpus():
    raw = CORPUS.read_bytes()
    if sha256(raw).hexdigest() != CORPUS_SHA256:
        raise ValueError('contextual_model_corpus_changed')
    return json.loads(raw, object_pairs_hook=unique_fields)


def validate_code(expected):
    if source_state() != expected or expected != IMPORTED_SOURCE:
        raise ValueError('contextual_model_source_changed')


def make_plan(model=FIXTURE_MODEL, split='development', cases=None):
    model_id(model)
    corpus = load_corpus()
    ids = [t['id'] for t in corpus['tasks']]
    if split not in ('development', 'holdout', 'all'):
        raise ValueError('invalid_split')
    if cases is not None and (not cases or len(cases) != len(set(cases)) or not set(cases) <= set(ids)):
        raise ValueError('invalid_case_selection')
    selected = [t for t in corpus['tasks'] if t['id'] in cases] if cases is not None else [
        t for t in corpus['tasks'] if split == 'all' or t['split'] == split]
    code = source_state()
    validate_code(code)
    rows = []
    with offline_guard() as attempts:
        for task in selected:
            # Existing evaluator independently verifies native Cartesian membership.
            prepared = task_result(task)
            native = prepared['native_ranking']
            body = ranking_request(native['input'])
            rules = {'scores': [{'cell_id': p['id'], 'fit': p['fit']} for p in native['pairs']]}
            rows.append({'case_id': task['id'], 'split': task['split'], 'native_input': native['input'],
                         'request_body': body, 'request_body_sha256': digest(body),
                         'positive_pairs': task['positive_pairs'],
                         'rules_relevance': contextual_relevance_grade(native['input'], rules, task['positive_pairs'])})
        if any(attempts.values()):
            raise ValueError('offline_transport_attempted')
    validate_code(code)
    plan = {'schema': 'contextual-model-evaluation-plan/v1', 'prompt_version': PROMPT,
            'corpus_sha256': CORPUS_SHA256, 'code': code, 'model': model,
            'max_calls_per_case': 1, 'max_request_bytes': 32000, 'max_output_tokens': 512,
            'mode': 'offline_authored', 'live_execution': 'not_installed',
            'cases': rows}
    return plan | {'id': 'ranking_plan_' + digest(plan)}


def validate_plan(plan, *, current=True):
    if (plan.get('id') != 'ranking_plan_' + digest({k: v for k, v in plan.items() if k != 'id'})
            or plan.get('corpus_sha256') != CORPUS_SHA256 or plan.get('prompt_version') != PROMPT
            or plan.get('mode') != 'offline_authored' or plan.get('max_calls_per_case') != 1):
        raise ValueError('contextual_model_plan_changed')
    if plan.get('max_request_bytes') != 32000 or plan.get('max_output_tokens') != 512:
        raise ValueError('contextual_model_plan_changed')
    tasks = {t['id']: t for t in load_corpus()['tasks']}
    ids = [c['case_id'] for c in plan['cases']]
    if not ids or len(ids) != len(set(ids)) or not set(ids) <= set(tasks):
        raise ValueError('contextual_model_membership_changed')
    for case in plan['cases']:
        task = tasks[case['case_id']]
        if (case['split'] != task['split'] or case['positive_pairs'] != task['positive_pairs']
                or sorted(case['native_input']['placements'], key=lambda r: r['video_id'])
                != sorted(task['catalog_rows'], key=lambda r: r['video_id'])
                or case['request_body'] != ranking_request(case['native_input'])
                or case['request_body_sha256'] != digest(case['request_body'])):
            raise ValueError('contextual_model_plan_changed')
        native_rules = rank_contextual_input(case['native_input'])
        scores = {'scores': [{'cell_id': p['id'], 'fit': p['fit']} for p in native_rules['pairs']]}
        if case['rules_relevance'] != contextual_relevance_grade(case['native_input'], scores, task['positive_pairs']):
            raise ValueError('contextual_model_baseline_changed')
    if current and make_plan(plan['model'], cases=[c['case_id'] for c in plan['cases']]) != plan:
        raise ValueError('contextual_model_plan_changed')


@contextmanager
def open_case(directory, saved, transport, *, attach=True, key=True):
    runtime = create_runtime(directory / 'authored.sqlite3', media_dir=directory / 'media', initialize=False)
    metadata = AuthoredProviderMetadata()
    providers = create_provider_sessions(runtime.path, initialize=False, metadata=metadata, profiles=metadata.profiles)
    context = ProviderContext(runtime.operator.id, runtime.drafts.context, runtime.drafts.campaign_id,
        saved['session_digest'], saved['expires_at'], {'method': 'POST', 'path': 'offline/contextual-ranking', 'body': {}},
        lambda: None)
    credential = [metadata.keys[0]] if key else []
    foreground = ForegroundInference(providers, context, runtime.drafts.access, credential,
                                     completion_transport=transport)
    if attach:
        foreground.attach(runtime)
    service = create_contextual_evaluation(runtime, foreground, validate_code=validate_code)
    try:
        yield runtime, providers, foreground, service, context
    finally:
        foreground.close()


def _selection(providers, context, access):
    key = [AuthoredProviderMetadata.keys[0]]
    tab = uuid4().hex
    connection = providers.command('connect', {'operation_id': uuid4().hex, 'tab_id': tab}, key, context, access)['connection_id']
    catalog = providers.command('models', {'connection_id': connection, 'tab_id': tab,
                                          'search': FIXTURE_MODEL, 'cursor': None}, key, context, access)
    return providers.command('select', {'operation_id': uuid4().hex, 'connection_id': connection,
        'tab_id': tab, 'model_id': FIXTURE_MODEL, 'catalogue_revision': catalog['catalogue_revision'],
        'profile': 'planner', 'max_run_cost_usd': '0'}, key, context, access)['selection_id']


def rehearse(plan, output, *, transport=None):
    validate_plan(plan)
    if plan['model'] != FIXTURE_MODEL:
        raise ValueError('ranking_live_execution_not_installed')
    transport = AuthoredRankingTransport() if transport is None else transport
    if type(transport) is not AuthoredRankingTransport:
        raise ValueError('ranking_live_execution_not_installed')
    output = private_directory(output)
    manifest = {'schema': 'contextual-model-evaluation-journal/v1', 'plan': plan,
                'finalized': False, 'cases': [], 'error': None}
    write_new(output / 'plan.json', plan)
    with offline_guard() as attempts:
        checkpoint(output, manifest, None)
        for case in plan['cases']:
            try:
                validate_code(plan['code'])
                directory = output / case['case_id']
                directory.mkdir(mode=0o700)
                seed_native_campaign(directory, next(t for t in load_corpus()['tasks'] if t['id'] == case['case_id'])['catalog_rows'])
                saved = {'case_id': case['case_id'], 'session_digest': digest(uuid4().hex),
                         'expires_at': time() + 3600, 'operation_id': uuid4().hex, 'run_id': None}
                manifest['cases'].append(saved)
                checkpoint(output, manifest, None)
                with open_case(directory, saved, transport) as (runtime, providers, foreground, service, context):
                    # Provider metadata and admission are the existing native commands.
                    # Use original local authority for connection establishment.
                    selection = _selection(providers, context, foreground.access)
                    catalog = case['native_input']['catalog_id']
                    run = service.start(catalog, 1, selection, plan['model'], saved['operation_id'], plan['code'])
                    saved['run_id'] = run
                    checkpoint(output, manifest, None)
                    result = service.execute(run)
                saved['fixture_transport_calls'] = len(transport.requests)
                checkpoint(output, manifest, None)
                observation = result['observation']
                if (result['status'] != 'answered' or observation is None
                        or observation['actual_cost'] is None or observation['anomaly']
                        or result['result']['recovered']):
                    break
            except Exception as exc:
                manifest['error'] = type(exc).__name__
                checkpoint(output, manifest, None)
                break
        try:
            validate_code(plan['code'])
            manifest['finalized'] = len(manifest['cases']) == len(plan['cases']) and manifest['error'] is None
        except ValueError:
            manifest['error'] = 'source_changed'
        manifest['outbound_attempts'] = dict(attempts)
        checkpoint(output, manifest, None)
    report = inspect_sample(output)
    write_new(output / 'evaluation.json', report)
    return report


def inspect_sample(directory):
    directory = Path(directory).resolve()
    if not directory.is_relative_to(ROOT / '.local'):
        raise ValueError('private_evidence_required')
    manifest = read_json(directory / 'report.json')
    plan = read_json(directory / 'plan.json')
    validate_plan(plan, current=False)
    if manifest['plan'] != plan:
        raise ValueError('contextual_model_plan_changed')
    expected = {c['case_id']: c for c in plan['cases']}
    if (len({c['case_id'] for c in manifest['cases']}) != len(manifest['cases'])
            or any(c['case_id'] not in expected for c in manifest['cases'])):
        raise ValueError('contextual_model_membership_changed')
    observed = {c['case_id']: c for c in manifest['cases']}
    rows = []
    for case in plan['cases']:
        saved = observed.get(case['case_id'])
        row = {'case_id': case['case_id'], 'split': case['split'], 'status': 'not_run',
               'relevance': None, 'rules_relevance': case['rules_relevance'], 'evidence': None}
        if saved is not None and saved['run_id']:
            with open_case(directory / case['case_id'], saved, AuthoredRankingTransport(), attach=False, key=False) as (_, _, _, app, _):
                result = app.read(saved['run_id'])
                wire_hash = app.inference.request_hash(result['settings'], case['request_body'])
            # Bind native records and wire request to this exact independent case.
            if (result['source']['native_input'] != case['native_input']
                    or result['source']['code'] != plan['code'] or result['settings']['model'] != plan['model']
                    or result['settings']['max_output_tokens'] != plan['max_output_tokens']
                    or result['settings']['max_request_bytes'] != plan['max_request_bytes']
                    or digest(ranking_request(result['source']['native_input'])) != case['request_body_sha256']
                    or wire_hash != result['source']['request_sha256']):
                raise ValueError('contextual_model_evidence_changed')
            observation = result['observation']
            if observation is not None and (observation['request_hash'] != wire_hash
                    or observation['settings_hash'] != fingerprint(result['settings'])):
                raise ValueError('contextual_model_evidence_changed')
            row.update(status=result['status'], evidence=result)
            if (result['result'] and result['result'].get('ranking') is not None
                    and observation is not None):
                receipt = observation['receipt']
                if (receipt['inference']['evidence_id'] != package_fingerprint(result['source'])
                        or receipt['inference'] != result['result']['inference']
                        or ranking_response(case['native_input'], receipt, result['settings']) != result['result']['ranking']):
                    raise ValueError('contextual_model_evidence_changed')
                row['relevance'] = contextual_relevance_grade(case['native_input'], result['result']['ranking'], case['positive_pairs'])
        rows.append(row)
    stable = source_state() == plan['code'] == IMPORTED_SOURCE
    outbound_attempts = manifest.get('outbound_attempts')
    zero_outbound = (type(outbound_attempts) is dict
        and set(outbound_attempts) == {'external_transport_calls', 'effect_provider_calls'}
        and all(type(value) is int and value == 0 for value in outbound_attempts.values()))
    complete = (manifest['finalized'] and stable and len(observed) == len(expected)
        and zero_outbound and all(
            r['status'] == 'answered' and r['relevance'] is not None
            and r['evidence']['result']['source_validated'] is True
            and r['evidence']['result']['recovered'] is False and r['evidence']['observation'] is not None
            and r['evidence']['observation']['actual_cost'] is not None
            and not r['evidence']['observation']['anomaly'] for r in rows))
    certified = bool(complete and plan['code']['dirty'] is False)
    corpus = load_corpus()
    splits = []
    for split in ('development', 'holdout'):
        members = [r for r in rows if r['split'] == split]
        whole = {r['case_id'] for r in members} == {t['id'] for t in corpus['tasks'] if t['split'] == split}
        splits.append({'split': split, 'cases': len(members), 'complete': bool(certified and whole),
                       'mean_ndcg_at_3': sum(r['relevance']['ndcg_at_3'] for r in members) / len(members)
                           if certified and whole else None,
                       'mean_precision_at_1': sum(r['relevance']['precision_at_1'] for r in members) / len(members)
                           if certified and whole else None,
                       'rules_mean_ndcg_at_3': sum(r['rules_relevance']['ndcg_at_3'] for r in members) / len(members)
                           if certified and whole else None})
    observations = [r['evidence']['observation'] for r in rows
                    if r['evidence'] is not None and r['evidence']['observation'] is not None]
    known_cost = sum((Decimal(o['actual_cost']) for o in observations if o['actual_cost'] is not None), Decimal(0))
    return {'schema': 'contextual-model-evaluation/v1', 'plan_id': plan['id'], 'code': plan['code'],
            'corpus_sha256': CORPUS_SHA256, 'prompt_version': PROMPT, 'model': plan['model'],
            'case_ids': [c['case_id'] for c in plan['cases']], 'source_stable': stable,
            'complete': bool(complete), 'certified': certified, 'mode': 'offline_authored',
            'model_quality': 'not_evaluated_authored_responses_only', 'real_model_calls': 0,
            'full_corpus_complete': certified and len(rows) == len(corpus['tasks']),
            'production_promotion': 'blocked', 'participant_support': 0,
            'cases': rows, 'summary': splits, 'error': manifest['error'],
            'outbound_attempts': outbound_attempts,
            'fixture_inference_records': len(observations),
            'known_fixture_reported_cost_usd': str(known_cost),
            'fixture_billing_complete': bool(complete),
            'fixture_records_with_unknown_cost': sum(o['actual_cost'] is None for o in observations)}


def compare(reports):
    if len(reports) < 2:
        raise ValueError('compare_at_least_two_reports')
    signature = lambda r: (r['schema'], r['code'], r['corpus_sha256'], r['prompt_version'], r['case_ids'], r['mode'])
    if any(signature(r) != signature(reports[0]) for r in reports[1:]):
        raise ValueError('incomparable_contextual_model_reports')
    return {'schema': 'contextual-model-comparison/v1', 'complete': all(r['certified'] for r in reports),
            'models': [{'model': r['model'], 'summary': r['summary'] if r['certified'] else None,
                        'known_fixture_reported_cost_usd': r['known_fixture_reported_cost_usd'],
                        'fixture_billing_complete': r['fixture_billing_complete']} for r in reports],
            'model_quality': 'not_evaluated_authored_responses_only', 'production_promotion': 'blocked'}
