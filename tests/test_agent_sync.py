"""Detect shared edits and keep the local baseline intact on failures."""
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tools import agent_sync as s

class AgentSyncTests(unittest.TestCase):
    def fixture(self):
        return {'identity': {'actor': 'owner', 'key_fingerprint': 'fixture-owner'},
                'state': {'source_revision': 'same', 'active_change': None}, 'status': {'assets': 1},
                'changes': [{'id': 'task-1', 'actor': 'guest', 'status': 'active'}],
                'domain_audit': [{'id': 'audit-1', 'entity': 'memories', 'action': 'update'}],
                'documents': {n: {'sha256': 'old', 'content': 'fixture'} for n in s.DOCUMENTS}}

    def test_first_fetch_then_no_changes(self):
        report, baseline = s.summarize(self.fixture(), {})
        self.assertTrue(report['first_fetch_on_this_computer'])
        self.assertEqual(len(report['new_or_updated_changes']), 1)
        report, _ = s.summarize(self.fixture(), baseline)
        self.assertFalse(report['first_fetch_on_this_computer'])
        self.assertEqual(report['new_or_updated_changes'], [])
        self.assertEqual(report['domain_changes'], [])

    def test_same_task_finishes(self):
        value = self.fixture(); _, baseline = s.summarize(value, {})
        value['changes'][0].update(status='completed', summary='Actual result')
        report, _ = s.summarize(value, baseline)
        self.assertEqual(report['new_or_updated_changes'][0]['status'], 'completed')

    def test_browser_edit_and_document_edit_without_source_or_count_change(self):
        value = self.fixture(); _, baseline = s.summarize(value, {})
        value['domain_audit'].insert(0, {'id': 'audit-2', 'action': 'update'})
        value['documents']['docs/AGENT_STATE.md']['sha256'] = 'new'
        report, _ = s.summarize(value, baseline)
        self.assertFalse(report['source_changed_since_fetch'])
        self.assertEqual(report['domain_changes'][0]['id'], 'audit-2')
        self.assertEqual(report['documents_changed_since_fetch'], ['docs/AGENT_STATE.md'])

    def test_history_gap(self):
        _, baseline = s.summarize(self.fixture(), {})
        value = self.fixture(); value['changes'] = [{'id': 'other'}]; value['domain_audit'] = []
        report, _ = s.summarize(value, baseline)
        self.assertEqual(report['history_gap'], {'collaboration': True, 'domain': True})

    def test_failure_no_checkpoint_and_separate_actors(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, 'home', return_value=Path(tmp)), \
             patch.object(s, 'collect', return_value=self.fixture()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(s.main([]), 0)
            path = Path(tmp)/'.ourverse/sync-ourverse-example-owner.json'; original = path.read_bytes()
            with patch.object(s, 'collect', side_effect=RuntimeError('fixture failure')), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(s.main([]), 2)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(s.main(['--no-checkpoint']), 0)
            self.assertEqual(path.read_bytes(), original)
            gap = self.fixture(); gap['changes'] = [{'id': 'window-without-old-anchor'}]
            with patch.object(s, 'collect', return_value=gap), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(s.main([]), 2)
            self.assertEqual(path.read_bytes(), original)  # Repeated sync cannot silently acknowledge a gap.
            value = self.fixture(); value['identity'] = {'actor': 'guest', 'key_fingerprint': 'fixture-guest'}
            with patch.object(s, 'collect', return_value=value): self.assertEqual(s.main([]), 0)
            self.assertTrue(path.with_name('sync-ourverse-example-guest.json').exists())

    def test_rotated_key_is_fresh(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, 'home', return_value=Path(tmp)), \
             patch.object(s, 'collect', return_value=self.fixture()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(s.main([]), 0)
            value = self.fixture(); value['identity']['key_fingerprint'] = 'rotated'
            output = io.StringIO()
            with patch.object(s, 'collect', return_value=value), contextlib.redirect_stdout(output):
                self.assertEqual(s.main([]), 0)
            self.assertTrue(json.loads(output.getvalue())['first_fetch_on_this_computer'])

    def test_change_during_fetch_is_rejected(self):
        value = self.fixture()
        def control(alias, action):
            if action == 'whoami': return value['identity']
            if action == 'state': return value['state']
            result = copy.deepcopy(value['changes']); value['changes'][0]['status'] = 'completed'
            return {'changes': result}
        def download(alias, remote, local): Path(local).write_text('fixture', encoding='utf-8')
        with patch.object(s.cloud, 'control', side_effect=control), patch.object(s.cloud, 'download', side_effect=download), \
             patch.object(s, 'read_domain', return_value=[]):
            with self.assertRaisesRegex(RuntimeError, 'during sync'): s.collect('ourverse-example')

if __name__ == '__main__': unittest.main()
