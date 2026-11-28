import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from types import ModuleType, SimpleNamespace
import os
import io
from contextlib import redirect_stdout

from eval_runner import RequestFailure, run_evaluation


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.directory.cleanup)
        self.questions = [
            dict(id=str(i), category='顺序推理', question=f'题目{i}', answer='甲')
            for i in range(3)
        ]

    def run_case(self, answer_fn):
        return run_evaluation(self.questions, answer_fn, self.directory.name,
                              {'run_type': 'mock'})

    def test_middle_failure_continues_and_saves_all_records(self):
        def answer(question):
            if question['id'] == '1':
                raise RequestFailure('SimulatedTimeout')
            return '甲'
        report, path = self.run_case(answer)
        self.assertEqual([r['status'] for r in report['results']],
                         ['success', 'failed', 'success'])
        self.assertIsNone(report['results'][1]['is_correct'])
        self.assertEqual(report['accuracy'], 2 / 3)
        self.assertEqual(report['successful_accuracy'], 1)
        self.assertTrue(report['completed'])
        lines = (path.parent / report['progress_file']).read_text(encoding='utf-8').splitlines()
        self.assertEqual(len(lines), 3)
        self.assertEqual(json.loads(path.read_text(encoding='utf-8')), report)

    def test_wrong_answer_is_successful_request(self):
        report, _ = self.run_case(lambda question: '乙')
        self.assertEqual(report['failed_count'], 0)
        self.assertEqual(report['success_count'], 3)
        self.assertEqual(report['accuracy'], 0)

    def test_all_failures_have_no_successful_accuracy(self):
        def fail(question):
            raise RequestFailure('SimulatedTimeout')
        report, _ = self.run_case(fail)
        self.assertEqual(report['failed_count'], 3)
        self.assertIsNone(report['successful_accuracy'])

    def test_empty_answer_is_recorded_as_failure(self):
        report, _ = self.run_case(lambda question: '   ')
        self.assertEqual(report['results'][0]['error_type'], 'EmptyOrInvalidAnswer')

    def test_fatal_failure_stops_and_marks_pending(self):
        def fail(question):
            raise RequestFailure('AuthenticationError', fatal=True)
        report, _ = self.run_case(fail)
        self.assertEqual(report['failed_count'], 1)
        self.assertEqual(report['pending_count'], 2)
        self.assertFalse(report['completed'])
        self.assertEqual(report['category_stats']['顺序推理']['pending_count'], 2)

    def test_interrupt_retains_previous_checkpoint(self):
        def interrupt(question):
            if question['id'] == '1':
                raise KeyboardInterrupt
            return '甲'
        with self.assertRaises(KeyboardInterrupt):
            self.run_case(interrupt)
        report_path = next(Path(self.directory.name).glob('results_*.json'))
        report = json.loads(report_path.read_text(encoding='utf-8'))
        self.assertEqual(report['success_count'], 1)
        self.assertEqual(report['pending_count'], 2)
        self.assertFalse(report['completed'])

    def test_unexpected_programming_error_is_not_swallowed(self):
        def broken(question):
            raise TypeError('bug')
        with self.assertRaises(TypeError):
            self.run_case(broken)

    def test_resume_uses_journal_ahead_of_report_without_repeating_requests(self):
        def interrupt(question):
            if question['id'] == '2':
                raise KeyboardInterrupt
            return '甲'
        with self.assertRaises(KeyboardInterrupt):
            self.run_case(interrupt)
        path = next(Path(self.directory.name).glob('results_*.json'))
        stale = json.loads(path.read_text(encoding='utf-8'))
        stale['results'] = stale['results'][:1]
        path.write_text(json.dumps(stale, ensure_ascii=False), encoding='utf-8')
        requested = []
        def answer(question):
            requested.append(question['id'])
            return '甲'
        report, returned = run_evaluation(self.questions, answer, self.directory.name,
                                          {'run_type': 'mock'}, resume_from=path)
        self.assertEqual(requested, ['2'])
        self.assertEqual(report['correct_count'], 3)
        self.assertEqual(returned, path.resolve())

    def test_resume_rejects_changed_configuration_before_request(self):
        _, path = self.run_case(lambda question: '甲')
        with self.assertRaises(ValueError):
            run_evaluation(self.questions, lambda question: self.fail('unexpected request'),
                           self.directory.name, {'run_type': 'api'}, resume_from=path)

    def test_transient_file_lock_retries_save_without_repeating_request(self):
        original = os.replace
        calls = 0
        requested = []
        def replace(source, target):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise PermissionError('simulated file lock')
            return original(source, target)
        with patch('eval_runner.os.replace', side_effect=replace), patch('eval_runner.time.sleep'):
            report, _ = self.run_case(lambda question: requested.append(question['id']) or '甲')
        self.assertEqual(requested, ['0', '1', '2'])
        self.assertEqual(report['correct_count'], 3)

    def test_persistent_replace_lock_uses_new_snapshot_without_repeating_requests(self):
        requested = []
        with patch('eval_runner.os.replace', side_effect=PermissionError('persistent lock')), \
                patch('eval_runner.time.sleep'):
            report, path = self.run_case(lambda question: requested.append(question['id']) or '甲')
        self.assertEqual(requested, ['0', '1', '2'])
        self.assertTrue(report['completed'])
        self.assertEqual(report['snapshot_recovery_count'], 4)
        saved = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(saved['correct_count'], 3)

    def test_cli_check_does_not_start_evaluation(self):
        import main
        with patch('sys.argv', ['main.py', '--check-only']), \
                patch.object(main, 'run_evaluation') as evaluate, \
                redirect_stdout(io.StringIO()):
            self.assertEqual(main.main(), 0)
            evaluate.assert_not_called()

    def test_cli_demo_never_imports_sdk(self):
        import main
        with patch('sys.argv', ['main.py', '--demo', '--report-dir', self.directory.name]), \
                patch.dict('sys.modules', {'openai': None}), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(main.main(), 0)
        report_path = next(Path(self.directory.name).glob('results_*.json'))
        report = json.loads(report_path.read_text(encoding='utf-8'))
        self.assertEqual(report['run_type'], 'mock')
        self.assertEqual(report['failed_count'], 1)
        self.assertEqual(len(report['results']), report['total'])

    def test_cli_api_failure_adapter_without_network(self):
        import main
        fake_sdk = ModuleType('openai')
        class FakeAPIError(Exception):
            status_code = 429
        fake_sdk.APIError = FakeAPIError
        client = MagicMock()
        fake_sdk.OpenAI = MagicMock(return_value=client)
        response = SimpleNamespace(choices=[SimpleNamespace(
            finish_reason='stop', message=SimpleNamespace(content='甲'))])
        calls = 0
        def request(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise FakeAPIError()
            return response
        client.chat.completions.create.side_effect = request
        with patch('sys.argv', ['main.py', '--report-dir', self.directory.name]), \
                patch.dict('sys.modules', {'openai': fake_sdk}), \
                patch.dict(os.environ, {'DEEPSEEK_API_KEY': 'offline-test-placeholder'}), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(main.main(), 1)
        report_path = next(Path(self.directory.name).glob('results_*.json'))
        report = json.loads(report_path.read_text(encoding='utf-8'))
        self.assertEqual(report['failed_count'], 1)
        self.assertTrue(report['completed'])
        self.assertEqual(calls, report['total'])
        self.assertEqual(client.chat.completions.create.call_args.kwargs['messages'][0]['content'],
                         report['prompt'])


if __name__ == '__main__':
    unittest.main()
