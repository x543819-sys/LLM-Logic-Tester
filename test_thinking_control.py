import io
import json
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from analyze_thinking_control import analyze
from build_thinking_control import build_plan
from check_dataset import check_dataset
from eval_runner import run_evaluation, summarize
from model_client import make_answerer
from render_thinking_comparison import render


class ThinkingControlTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).parent
        self.base = json.loads((self.root / 'datasets/repeat_control.json').read_text(encoding='utf-8'))
        self.trials = build_plan(self.base)

    def test_paired_plan_is_balanced_reproducible_and_preserves_inputs(self):
        self.assertEqual(len(self.trials), 54)
        self.assertEqual(Counter(q['thinking_mode'] for q in self.trials), {'enabled': 27, 'disabled': 27})
        self.assertEqual(self.trials, build_plan(self.base))
        source = {q['id']: q for q in self.base}
        for trial in self.trials:
            original = source[trial['paired_trial_id']]
            for field in ('question', 'answer', 'verification'):
                self.assertEqual(trial[field], original[field])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(check_dataset(self.trials, require_verification=True)['checked'], 54)

    def fake_sdk(self, finish='stop'):
        sdk = ModuleType('openai')
        sdk.APIError = type('APIError', (Exception,), {})
        client = MagicMock()
        sdk.OpenAI = MagicMock(return_value=client)
        client.chat.completions.create.return_value = SimpleNamespace(
            model='served', system_fingerprint='fingerprint',
            choices=[SimpleNamespace(finish_reason=finish,
                message=SimpleNamespace(content='月队', reasoning_content='not persisted'))],
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50, total_tokens=150,
                                  completion_tokens_details=SimpleNamespace(reasoning_tokens=45)))
        return sdk, client

    def test_only_mode_changes_in_request_payload(self):
        sdk, client = self.fake_sdk()
        with patch.dict('sys.modules', {'openai': sdk}):
            answer = make_answerer('placeholder', 'fixed', thinking='per-trial', max_tokens=4096)
            for mode in ('disabled', 'enabled'):
                answer(dict(question='same question', thinking_mode=mode))
        off, on = [call.kwargs.copy() for call in client.chat.completions.create.call_args_list]
        self.assertEqual(off.pop('extra_body'), {'thinking': {'type': 'disabled'}})
        self.assertEqual(on.pop('extra_body'), {'thinking': {'type': 'enabled'}})
        self.assertEqual(off, on)
        self.assertEqual(off['max_tokens'], 4096)

    def test_truncation_preserves_usage_but_not_a_scored_answer(self):
        sdk, _ = self.fake_sdk(finish='length')
        with tempfile.TemporaryDirectory(dir=self.root) as directory, \
                patch.dict('sys.modules', {'openai': sdk}), redirect_stdout(io.StringIO()):
            answer = make_answerer('placeholder', 'fixed', thinking='enabled', max_tokens=4096)
            report, _ = run_evaluation([self.trials[0]], answer, directory, {'run_type': 'mock'})
        record = report['results'][0]
        self.assertEqual(record['error_type'], 'TruncatedAnswer')
        self.assertEqual(record['usage']['reasoning_tokens'], 45)
        self.assertEqual(record['system_fingerprint'], 'fingerprint')
        self.assertTrue(record['reasoning_observed'])
        self.assertIsNone(record['is_correct'])
        self.assertIsNone(record['model_answer'])
        self.assertNotIn('reasoning_content', record)

    def test_analysis_separates_modes_and_excludes_failed_pairs(self):
        records = []
        for trial in self.trials:
            correct = trial['thinking_mode'] == 'enabled'
            records.append(dict(id=trial['id'], question=trial['question'], category=trial['category'],
                                expected_answer=trial['answer'], model_answer=trial['answer'] if correct else 'wrong',
                                is_correct=correct, status='success', thinking_mode=trial['thinking_mode'],
                                paired_trial_id=trial['paired_trial_id'], parent_id=trial['parent_id'],
                                condition_version=trial['condition_version']))
        report = dict(summarize(self.trials, records), results=records, run_type='api',
                      dataset_split='thinking', run_id='test', request_config={'thinking': 'per-trial', 'max_tokens': 4096})
        result = analyze(report, self.trials)
        self.assertEqual(result['modes']['enabled']['correct_count'], 27)
        self.assertEqual(result['modes']['disabled']['correct_count'], 0)
        self.assertEqual(result['paired_outcomes']['off_wrong_on_correct'], 27)
        records[0].update(status='failed', is_correct=None, model_answer=None)
        result = analyze(report, self.trials)
        self.assertEqual(result['paired_outcomes']['unavailable'], 1)

    def test_comparison_renderer_rejects_mismatched_runs(self):
        with self.assertRaises(ValueError):
            render({'run_id': 'a'}, {'run_id': 'b'}, self.root / 'unexpected.html')


if __name__ == '__main__':
    unittest.main()
