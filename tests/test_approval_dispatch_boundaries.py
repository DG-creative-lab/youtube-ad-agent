"""Invalidate consent during real access decisions, not a mocked final validator."""
import unittest
from unittest.mock import patch
from secrets import token_urlsafe

from campaign_agent.adapters.sqlite_drafts import SQLiteDraftRepository
from campaign_agent.adapters.sqlite_viewer import SQLiteViewerStorage
from campaign_agent.adapters.sqlite_planner_startup import initialize_publications
from campaign_agent.bootstrap.runtime import create_runtime
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.publications import Publications
import test_approval_lifecycle as fixtures


class ApprovalAccessBoundaryTests(unittest.TestCase):
    def fixture(self, *, approved=True):
        case = fixtures.ApprovalLifecycleTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        if approved:
            case.approve(operation_id='a' * 32)
        return case

    @staticmethod
    def invalidate(case, failure):
        if failure == 'expiry':
            case.now[0] += 604800
        else:
            case.authority.generation += 1

    def probe(self, case, invoke, *, at=None, failure=None):
        decide = case.authority.decide
        checkpoints = []
        def delayed(request):
            checkpoints.append(request.capability)
            if len(checkpoints) == at:
                self.invalidate(case, failure)
            return decide(request)
        with patch.object(case.authority, 'decide', side_effect=delayed):
            invoke()
        return checkpoints

    def test_new_and_cached_exports_recheck_consent_after_every_access_decision(self):
        for cached in (False, True):
            baseline = self.fixture()
            if cached:
                baseline.drafts.export_setup(*baseline.ref, operation_id='e' * 32)
            # Enumerate observable authorization checkpoints from an allowed
            # command. No private guard call count or implementation order is pinned.
            checkpoints = self.probe(baseline, lambda: baseline.drafts.export_setup(
                *baseline.ref, operation_id='e' * 32))
            for failure in ('expiry', 'generation'):
                for at in range(1, len(checkpoints) + 1):
                    with self.subTest(cached=cached, failure=failure, checkpoint=at):
                        case = self.fixture()
                        if cached:
                            case.drafts.export_setup(*case.ref, operation_id='e' * 32)
                        before = case.count('package_approval_commands')
                        decide = case.authority.decide
                        reached = []
                        def delayed(request):
                            reached.append(request.capability)
                            if len(reached) == at:
                                self.invalidate(case, failure)
                            return decide(request)
                        with patch.object(case.authority, 'decide', side_effect=delayed):
                            with self.assertRaises(PackageConflict):
                                case.drafts.export_setup(*case.ref, operation_id='e' * 32)
                        self.assertGreaterEqual(len(reached), at)
                        self.assertEqual(case.count('package_approval_commands'), before)

    def publication(self, case):
        initialize_publications(case.path)
        runtime = create_runtime(case.path, media_dir=case.media, access=case.authority,
                                 approval_clock=lambda: case.now[0])
        # The independent publication clock stays fixed: expiry of package
        # consent must be the reason for denial, rather than link expiry.
        service = Publications(SQLiteViewerStorage(case.path), None, None,
                               clock=lambda: 1_800_000_000, new_token=lambda: token_urlsafe(32))
        return lambda: service.publish(runtime, *case.ref)

    def test_publication_rolls_back_links_when_access_delays_invalidate_consent(self):
        baseline = self.fixture()
        invoke = self.publication(baseline)
        checkpoints = self.probe(baseline, invoke)
        self.assertEqual(baseline.count('public_comparisons'), 2)
        for failure in ('expiry', 'generation'):
            for at in range(1, len(checkpoints) + 1):
                with self.subTest(failure=failure, checkpoint=at):
                    case = self.fixture()
                    invoke = self.publication(case)
                    with self.assertRaises(PackageConflict):
                        self.probe(case, invoke, at=at, failure=failure)
                    self.assertEqual(case.count('public_comparisons'), 0)

    def test_new_approval_rolls_back_if_final_access_delays_invalidate_written_consent(self):
        def attempt(case, *, at=None, failure=None):
            written = [False]
            decisions = []
            append = SQLiteDraftRepository.append_approval_grant
            decide = case.authority.decide
            def capture(records, key, grant):
                append(records, key, grant)
                written[0] = True
            def delayed(request):
                if written[0] and request.capability == 'youtube:campaign.approve':
                    decisions.append(request.capability)
                    if len(decisions) == at:
                        self.invalidate(case, failure)
                return decide(request)
            with patch.object(SQLiteDraftRepository, 'append_approval_grant', capture), \
                 patch.object(case.authority, 'decide', side_effect=delayed):
                case.approve(operation_id='a' * 32)
            return decisions
        checkpoints = attempt(self.fixture(approved=False))
        self.assertTrue(checkpoints)
        for failure in ('expiry', 'generation'):
            for at in range(1, len(checkpoints) + 1):
                with self.subTest(failure=failure, checkpoint=at):
                    case = self.fixture(approved=False)
                    with self.assertRaises(PackageConflict): attempt(case, at=at, failure=failure)
                    self.assertEqual(case.count('package_approval_commands'), 0)
                    self.assertEqual(case.count('package_approval_grants'), 0)
                    self.assertEqual(case.legacy(), [])

    def test_expiry_is_sampled_after_the_last_authority_observation(self):
        baseline = self.fixture()
        observe = baseline.authority.approval_generation
        observations = []
        def traced(*args):
            observations.append(True)
            return observe(*args)
        with patch.object(baseline.authority, 'approval_generation', side_effect=traced):
            baseline.drafts.export_setup(*baseline.ref, operation_id='e' * 32)
        case = self.fixture()
        observe = case.authority.approval_generation
        reached = []
        def slow(*args):
            generation = observe(*args)
            reached.append(True)
            if len(reached) == len(observations):
                self.invalidate(case, 'expiry')
            return generation
        with patch.object(case.authority, 'approval_generation', side_effect=slow):
            with self.assertRaisesRegex(PackageConflict, 'expired'):
                case.drafts.export_setup(*case.ref, operation_id='e' * 32)
        self.assertEqual(len(reached), len(observations))
        self.assertEqual(case.count('package_approval_commands'), 1)
