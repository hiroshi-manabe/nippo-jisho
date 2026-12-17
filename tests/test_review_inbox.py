import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import review_inbox as inbox
import external_ai_review as review
import alignment_queue as queue


class AlignmentQueueTests(unittest.TestCase):
    def test_comments_do_not_change_baseline_but_typeface_does(self):
        line = {'id': 'x', 'runs': [{'text': 'A', 'typeface': 'roman'}]}
        page = {'zones': [{'kind': 'column', 'lines': [line]}]}
        baseline = queue.body(page)
        asset = {'rows': [dict(line, scan_mapping={'x': 1})]}
        line['note'] = 'New commentary'
        page['zones'][0]['note'] = 'New credit'
        self.assertEqual(queue.body(page), baseline)
        self.assertTrue(queue.usable(asset, baseline))
        line['runs'] = [{'text': 'A', 'typeface': 'italic'}]
        self.assertNotEqual(queue.body(page), baseline)
        self.assertFalse(queue.usable(asset, queue.body(page)))
        self.assertFalse(queue.usable({'rows': [line]}, queue.body(page)))

    def test_missing_or_stale_precedes_displayable(self):
        jobs = [(name, dict(page=name, usable=visible, human_reviewed=human))
                for name, visible, human in [('a', True, False), ('b', False, True),
                                             ('c', False, False), ('d', True, True)]]
        self.assertEqual([k for k, _ in sorted(jobs, key=queue.priority)], list('cbad'))


class InboxTests(unittest.TestCase):
    def test_alignment_publication_retries_without_regeneration(self):
        job = {'kind': 'alignment', 'status': 'publication_pending', 'commit': 'a'}
        ledger = {'jobs': {'alignment:f446': job}}
        with patch.object(inbox, 'run', side_effect=[
            'a\n', '0', inbox.subprocess.CalledProcessError(1, ['git', 'push']),
            'a\n', '0', '',
        ]) as run:
            inbox.publish_alignments(ledger)
            self.assertEqual(job['status'], 'publication_pending')
            self.assertIn('publication_error', job)
            inbox.publish_alignments(ledger)
            self.assertEqual(job['status'], 'succeeded')
            self.assertNotIn('publication_error', job)
            self.assertEqual(run.call_count, 6)

    def test_alignment_publication_never_pushes_unknown_or_diverged_commits(self):
        job = {'kind': 'alignment', 'status': 'publication_pending', 'commit': 'a'}
        ledger = {'jobs': {'alignment:f446': job}}
        for responses in (['a\nunknown\n'], ['a\n', '1']):
            with patch.object(inbox, 'run', side_effect=responses) as run:
                inbox.publish_alignments(ledger)
                self.assertEqual(job['status'], 'publication_pending')
                self.assertNotIn(('git', 'push'), [c.args for c in run.call_args_list])

    def test_find_input_uses_manifest_hash_across_relay_and_local_archives(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local, relay = root / 'local', root / 'relay'
            local.mkdir(); relay.mkdir()
            manifest = b'{"package_id":"trial"}'
            with zipfile.ZipFile(root / 'result.zip', 'w') as z:
                z.writestr('result.json', json.dumps({'input_manifest_sha256': inbox.digest(manifest)}))
            with zipfile.ZipFile(local / 'same-input.zip', 'w') as z:
                z.writestr('manifest.json', b'old manifest')
            (local / 'broken-input.zip').write_bytes(b'partial unrelated archive')
            with zipfile.ZipFile(relay / 'same-input.zip', 'w') as z:
                z.writestr('manifest.json', manifest)
            with patch.object(inbox, 'RELAY_INPUT', relay):
                self.assertEqual(inbox.find_input(root / 'result.zip', local), relay / 'same-input.zip')
                (relay / 'same-input.zip').unlink()
                with self.assertRaisesRegex(ValueError, 'No matching input'):
                    inbox.find_input(root / 'result.zip', local)

    def setUp(self):
        # Queue tests must never discover the real corpus or launch real jobs.
        discovery = patch('alignment_queue.discover', return_value=[])
        discovery.start()
        self.addCleanup(discovery.stop)
        execution = patch.object(inbox.subprocess, 'run', side_effect=AssertionError('Unexpected real job execution in inbox unit test'))
        execution.start()
        self.addCleanup(execution.stop)

    def test_stable_file_and_content_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / 'returned.zip'
            path.write_bytes(b'first')
            ledger = {'observed': {}}
            self.assertEqual(inbox.discover_results(folder, ledger, 0), [])
            self.assertEqual(inbox.discover_results(folder, ledger, 59), [])
            first = inbox.discover_results(folder, ledger, 60)[0][0]
            path.write_bytes(b'second')
            self.assertEqual(inbox.discover_results(folder, ledger, 61), [])
            second = inbox.discover_results(folder, ledger, 121)[0][0]
            self.assertNotEqual(first, second)

    def test_nested_human_requests(self):
        self.assertTrue(inbox.needs_human({'pages': [{'changes': [{'second_opinion': True}]}]}))
        self.assertTrue(inbox.needs_human({'changes': [{'message': 'Check crop'}]}))
        self.assertFalse(inbox.needs_human({'changes': [{'after': 'text', 'second_opinion': False}]}))

    def test_ids(self):
        self.assertEqual(review.normalize_page_id(241), 'bnf-f0241')
        self.assertEqual(review.normalize_page_id('bodleian-f0090v'), 'bodleian-f0090v')
        with self.assertRaises(ValueError):
            review.normalize_page_id('../bad')

    def test_dirty_queue_preserves_unattempted_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            def run(*args):
                if args[0] == 'gh':
                    return json.dumps([[{'number': 1, 'title': 'Correction', 'body': '{}'}]])
                return ' M user-file'
            with patch.object(inbox, 'STATE', folder / 'state'), patch.object(inbox, 'INCOMING', folder / 'incoming'), patch.object(inbox, 'run', side_effect=run):
                inbox.cycle()
            ledger = json.loads((folder / 'state/ledger.json').read_text())
            self.assertEqual(ledger['jobs'], {})
            self.assertIn('Tracked changes', ledger['paused'])

    def test_failure_is_not_retried(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            def run(*args):
                if args[0] == 'gh':
                    return json.dumps([[{'number': 1, 'title': 'Bad JSON', 'body': '{}'}]])
                return '0' if 'rev-list' in args else ''
            with patch.object(inbox, 'STATE', folder / 'state'), patch.object(inbox, 'INCOMING', folder / 'incoming'), patch.object(inbox, 'run', side_effect=run):
                inbox.cycle()
                first = (folder / 'state/ledger.json').read_text()
                inbox.cycle()
                self.assertEqual(first, (folder / 'state/ledger.json').read_text())

    def test_pending_closure_retries_without_reapplying(self):
        with tempfile.TemporaryDirectory() as tmp:
            reports = Path(tmp)
            path = reports / 'issue-17.json'
            path.write_text(json.dumps({'status': 'publication_pending', 'commit': 'a' * 40, 'pushed': True}))
            ledger = {'jobs': {'issue:17:old': {'kind': 'issue', 'number': 17, 'status': 'failed'}}}
            with patch('process_correction_issue.resume_publication', side_effect=[RuntimeError('HTTP 502'), {'status': 'closed'}]) as resume:
                inbox.recover_closures(ledger, {17}, reports)
                self.assertEqual(ledger['closures']['17']['status'], 'retry_pending')
                inbox.recover_closures(ledger, {17}, reports)
                self.assertEqual(ledger['closures']['17']['status'], 'closed')
                self.assertEqual(ledger['closures']['17']['attempts'], 2)
                self.assertEqual(resume.call_count, 2)
                self.assertEqual(ledger['jobs']['issue:17:old']['status'], 'succeeded')

    def test_closed_or_unpushed_issue_is_not_retried(self):
        with tempfile.TemporaryDirectory() as tmp:
            reports = Path(tmp)
            closed = reports / 'issue-18.json'
            closed.write_text(json.dumps({'status': 'publication_pending', 'commit': 'b' * 40, 'pushed': True}))
            unpushed = reports / 'issue-19.json'
            unpushed.write_text(json.dumps({'status': 'publication_pending', 'commit': 'c' * 40, 'pushed': False}))
            ledger = {}
            with patch('process_correction_issue.resume_publication') as resume, \
                 patch.object(inbox, 'run', return_value=json.dumps({'state': 'closed'})):
                inbox.recover_closures(ledger, {19}, reports)
            resume.assert_not_called()
            self.assertEqual(json.loads(closed.read_text())['status'], 'closed')
            self.assertEqual(ledger['closures']['19']['status'], 'manual_publication_check')

    def test_open_issue_overrides_inaccurate_local_closed_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            reports = Path(tmp)
            path = reports / 'issue-17.json'
            path.write_text(json.dumps({'status': 'closed', 'commit': 'a' * 40, 'pushed': True}))
            ledger = {'jobs': {'issue:17:old': {'kind': 'issue', 'number': 17, 'status': 'failed'}}}
            with patch('process_correction_issue.resume_publication', side_effect=RuntimeError('temporary')) as resume:
                inbox.recover_closures(ledger, {17}, reports)
            resume.assert_called_once_with(17)
            self.assertEqual(json.loads(path.read_text())['status'], 'publication_pending')
            self.assertEqual(ledger['closures']['17']['status'], 'retry_pending')
