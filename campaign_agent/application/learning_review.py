"""Human decisions over existing campaign evidence; no inference or collection."""
import json
import re
from datetime import datetime, timezone

from campaign_agent.domain.errors import PackageConflict
from campaign_agent.domain.fingerprints import package_fingerprint
from campaign_agent.learning import _reference


class CampaignLearning:
    def __init__(self, findings):
        self.findings, self.tests, self.drafts = findings, findings.tests, findings.drafts
        self.storage = findings.storage
        c = self.drafts.context
        self.identity = (self.drafts.scope.client_id, self.drafts.scope.brand_id, self.drafts.campaign_id,
                         c.workspace_id, c.installation_id)

    @property
    def scope(self):
        return self.identity[:3]

    def require(self, records, action=None):
        d, c = self.drafts, self.drafts.context
        if self.identity != (d.scope.client_id, d.scope.brand_id, d.campaign_id, c.workspace_id, c.installation_id):
            raise PermissionError('Learning belongs to another workspace or campaign.')
        d.require('youtube:campaign.read')
        d._require_owner(records.drafts)
        if action:
            d.require('youtube:campaign.draft' if action == 'prepare' else 'youtube:learning.manage')

    def allowed(self, records, action):
        try:
            self.require(records, action)
            return True
        except PermissionError:
            return False

    def target(self, records):
        draft = self.drafts.read_from(records.drafts)
        if draft is None:
            return None, None, None
        review, _ = self.drafts._review_from(records.drafts, self.drafts.campaign_id, draft['revision'])
        return draft, review['package'], {'campaign_id': self.drafts.campaign_id,
            'revision': draft['revision'], 'fingerprint': review['fingerprint']}

    def evidence(self, records, test, snapshot):
        return {'test_id': test['id'], 'creative_version': test['creative_version'],
            'comparison_version': test['comparison_version'], 'source_revision': test['revision'],
            'source_fingerprint': test['fingerprint'], 'snapshot': snapshot,
            'decision': self.tests.snapshot_decision(snapshot, self.tests.initial_batch_checkpoint_from(records, snapshot)) if snapshot else None,
            'current_assignments': self.tests.assignment_rows_from(records, test, 'participant')}

    def project(self, records, row, draft, package, target):
        finding, retired, key = json.loads(row[0]), bool(row[1]), row[2]
        test = self.tests.test_from(records, finding['test_id'])
        raw = records.learning_snapshot(self.scope, test['id'], finding['snapshot_id'])
        snapshot = json.loads(raw) if raw else None
        evidence = self.evidence(records, test, snapshot)
        current = bool(snapshot and self.findings._current_source(records, test, snapshot['id']))
        correction = self.tests.performance.correction_for_comparison_from(records, test['package'], test['creative_version'])
        current = current and correction == test['source_correction']
        latest = records.latest_finding_row(self.scope, key)
        superseded = latest is None or json.loads(latest[0])['id'] != finding['id']
        eligible = self.findings._eligible(records, package, draft) if package and draft else None
        applicable = bool(current and not retired and not superseded and eligible and eligible['finding']['id'] == finding['id'])
        history = [json.loads(v) for v in records.learning_history(self.scope, finding['id'])]
        target_history = records.learning_history(self.scope, finding['id'],
            (target['revision'], target['fingerprint'])) if target else []
        kept = json.loads(target_history[0]) if target_history else None
        applied = bool(draft and draft.get('instruction_reuse', {}).get('finding', {}).get('id') == finding['id'])
        status = ('retired' if retired else 'superseded' if superseded else 'applied' if applied else
                  'kept_current' if kept and kept['action'] == 'keep' else 'pending' if applicable else 'inapplicable')
        explanation = ('Retired findings remain inspectable and cannot prepare drafts.' if retired else
            'A newer finding replaced this advice.' if superseded else
            'Source evidence or its buyer correction changed. Review the current experiment.' if not current else
            'This exact wording is already in the current draft.' if applied else
            'Current guidance was kept for this target. A new choice requires this refreshed review.' if status == 'kept_current' else
            'Eligible for an explicit, unapproved wording draft.' if applicable else
            'Requires a compatible fresh brief, unchanged baseline and policy, and a current keep-takes correction.')
        token = package_fingerprint({'finding': finding, 'retired': retired, 'superseded': superseded,
            'current': current, 'evidence': evidence, 'source_correction': correction, 'target': target,
            'eligible': eligible, 'latest_decision': history[0]['id'] if history else None})
        return {'finding': finding, 'evidence': evidence, 'status': status, 'explanation': explanation,
            'source_current': current, 'applicable': applicable, 'review_token': token,
            'target_decision_id': kept['id'] if kept else None,
            'can_prepare': applicable and self.allowed(records, 'prepare'),
            'can_keep': applicable and self.allowed(records, 'keep'),
            'can_retire': not retired and not superseded and self.allowed(records, 'retire'),
            'correction': eligible['correction'] if applicable else None,
            'history': history[:50], 'history_truncated': len(history) > 50}

    def read(self, finding_id=None):
        if finding_id is not None:
            _reference(finding_id)
        with self.storage.read() as records:
            self.require(records)
            draft, package, target = self.target(records)
            rows = records.learning_findings(self.scope)
            findings = [self.project(records, row, draft, package, target) for row in rows[:100]]
            if finding_id and not any(f['finding']['id'] == finding_id for f in findings):
                selected = records.learning_findings(self.scope, finding_id)
                if not selected:
                    raise LookupError('Finding unavailable in this campaign.')
                findings.append(self.project(records, selected[0], draft, package, target))
            tests = records.learning_tests(self.scope)
            evidence = []
            for raw in tests[:100]:
                test = json.loads(raw)
                snapshot = self.tests.latest_snapshot_from(records, test['id'])
                if not any(f['finding']['snapshot_id'] == (snapshot or {}).get('id') for f in findings):
                    evidence.append(self.evidence(records, test, snapshot))
            self.require(records)
            return {'campaign_id': self.drafts.campaign_id, 'target': target, 'findings': findings,
                    'experiments': evidence, 'truncated': len(rows) > 100 or len(tests) > 100}

    def command(self, data):
        fields = {'campaign_id', 'revision', 'fingerprint', 'finding_id', 'operation_id', 'store_id',
                  'review_token', 'action', 'reason', 'draft_permission'}
        if not isinstance(data, dict) or set(data) != fields or data.get('action') not in ('prepare', 'keep', 'retire'):
            raise ValueError('Send an exact Learning decision.')
        for key in ('finding_id', 'fingerprint', 'review_token', 'store_id'):
            _reference(data[key])
        if (not isinstance(data['operation_id'], str) or not re.fullmatch('[0-9a-f]{32}', data['operation_id'])
                or type(data['revision']) is not int or not 0 < data['revision'] < 2**63
                or data['campaign_id'] != self.drafts.campaign_id
                or not isinstance(data['reason'], str) or len(data['reason']) > 500
                or data['draft_permission'] != ('instruction_test' if data['action'] == 'prepare' else 'none')):
            raise ValueError('Supply the original target, bounded reason and explicit draft permission.')
        action, actor, operation = data['action'], self.drafts.operator.id, data['operation_id']
        digest = package_fingerprint(data)
        with self.storage.write() as records:
            self.require(records, action)
            self.drafts._require_store(records.drafts, data['store_id'])
            prior = records.learning_receipt(self.scope, actor, operation)
            if prior:
                if prior[0] != digest:
                    raise PackageConflict('This operation belongs to a different Learning decision.')
                self.require(records, action)
                return {**json.loads(prior[1]), 'recovered': True}
            package, draft = self.findings._target(records, data['campaign_id'], data['revision'], data['fingerprint'])
            target = {key: data[key] for key in ('campaign_id', 'revision', 'fingerprint')}
            rows = records.learning_findings(self.scope, data['finding_id'])
            if not rows:
                raise LookupError('Finding unavailable in this campaign.')
            shown = self.project(records, rows[0], draft, package, target)
            capability = {'prepare': 'can_prepare', 'keep': 'can_keep', 'retire': 'can_retire'}[action]
            if shown['review_token'] != data['review_token'] or not shown[capability]:
                raise PackageConflict('The finding, evidence, correction or target changed. Refresh Learning before deciding.')
            self.findings.require_decision_from(records, data['revision'], data['fingerprint'],
                data['finding_id'], shown['target_decision_id'])
            decision = {'id': package_fingerprint({'scope': self.identity, 'actor': actor, 'operation': operation}),
                'action': action, 'reason': data['reason'].strip(), 'actor_id': actor,
                'decided_at': datetime.now(timezone.utc).isoformat(), 'finding_id': data['finding_id'],
                'source': {'test_id': shown['finding']['test_id'], 'snapshot_id': shown['finding']['snapshot_id'],
                    'revision': shown['finding']['source_revision'], 'fingerprint': shown['evidence']['source_fingerprint']},
                'target': target, 'review_token': data['review_token']}
            result = {'decision': decision, 'recovered': False}
            if action == 'prepare':
                saved = self.findings.apply_from(records, data['campaign_id'], data['revision'], data['fingerprint'],
                    finding_id=data['finding_id'], correction_id=shown['correction']['id'], draft_permission=data['draft_permission'],
                    expected_decision_id=shown['target_decision_id'])
                result['draft_revision'] = saved['revision']
            elif action == 'retire':
                if not records.retire_finding(self.scope, data['finding_id']):
                    raise PackageConflict('Finding unavailable in this campaign.')
            self.require(records, action)
            records.append_learning_decision(self.scope, actor, operation, data['finding_id'], decision['id'], digest,
                                             json.dumps(decision), json.dumps(result))
            self.require(records, action)
            records.commit()
            return result
