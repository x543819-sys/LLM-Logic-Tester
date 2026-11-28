import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch

from evaluation_types import ModelReply
from eval_runner import run_evaluation, summarize
from model_client import make_answerer
from scoring import score_answer
from render_report import render_report
from rescore_report import rescore


class FrameworkFeatureTests(unittest.TestCase):
    def setUp(self):
        self.question = dict(id='one', category='顺序推理', question='谁最后到达？',
                             answer='小周', verification={'people': ['小周', '小吴']})
        self.directory = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.directory.cleanup)

    def test_punctuation_does_not_change_strict_metric(self):
        scores = score_answer('小周。', self.question)
        self.assertFalse(scores['is_correct'])
        self.assertTrue(scores['normalized_correct'])
        self.assertFalse(scores['format_valid'])

    def test_explanations_negations_and_multiple_answers_not_extracted(self):
        for answer in ('不是小周', '答案是小周', '小周或小吴', '无法确定，因为条件不足'):
            with self.subTest(answer=answer):
                scores = score_answer(answer, self.question)
                self.assertFalse(scores['is_correct'])
                self.assertFalse(scores['normalized_correct'])

    def test_original_answer_preserved_with_historical_whitespace_rule(self):
        scores = score_answer(' 小周\n', self.question)
        self.assertTrue(scores['is_correct'])
        self.assertEqual(scores['raw_answer'], ' 小周\n')

    def test_well_formed_wrong_answer_is_not_format_error(self):
        scores = score_answer('无法确定', self.question)
        self.assertFalse(scores['is_correct'])
        self.assertTrue(scores['format_valid'])

    def test_reply_telemetry_recorded_and_unknown_usage_not_fabricated(self):
        reply = ModelReply('小周', 'served-model-version', {'total_tokens': 0})
        with redirect_stdout(io.StringIO()):
            report, _ = run_evaluation([self.question], lambda _: reply,
                                      self.directory.name, {'run_type': 'mock'})
        self.assertEqual(report['telemetry']['total_tokens'], 0)
        self.assertIsNone(report['telemetry']['prompt_tokens'])
        self.assertEqual(report['telemetry']['served_models'], ['served-model-version'])
        self.assertGreaterEqual(report['results'][0]['latency_ms'], 0)

    def test_adapter_records_real_response_fields_and_only_sends_question(self):
        fake_sdk = ModuleType('openai')
        fake_sdk.APIError = type('APIError', (Exception,), {})
        client = MagicMock()
        fake_sdk.OpenAI = MagicMock(return_value=client)
        client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(finish_reason='stop', message=SimpleNamespace(content='小周'))],
            model='served-v123', usage=SimpleNamespace(prompt_tokens=10, completion_tokens=2, total_tokens=12))
        with patch.dict('sys.modules', {'openai': fake_sdk}):
            reply = make_answerer('offline-placeholder', 'fixed')(self.question)
        self.assertEqual(reply.served_model, 'served-v123')
        self.assertEqual(reply.usage['total_tokens'], 12)
        payload = client.chat.completions.create.call_args.kwargs
        self.assertEqual(payload['messages'], [{'role': 'system', 'content': 'fixed'},
                                             {'role': 'user', 'content': self.question['question']}])

    def test_history_missing_telemetry_and_normalized_metrics_stays_unknown(self):
        record = dict(id='one', category='顺序推理', status='success', is_correct=True)
        summary = summarize([self.question], [record])
        self.assertIsNone(summary['telemetry']['total_tokens'])
        self.assertIsNone(summary['telemetry']['mean_latency_ms'])
        self.assertIsNone(summary['normalized_accuracy'])

    def test_html_escapes_model_text_and_includes_offline_filters(self):
        record = dict(self.question, expected_answer='小周', model_answer='<script>alert(1)</script>',
                      is_correct=False, status='success')
        report = dict(results=[record], run_type='api', accuracy=0)
        output = render_report(report, Path(self.directory.name) / 'report.html')
        html = output.read_text(encoding='utf-8')
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('id="category"', html)
        self.assertIn('未记录', html)

    def test_offline_rescoring_preserves_strict_evidence_and_marks_derived(self):
        record = dict(id='one', category='顺序推理', question=self.question['question'],
                      expected_answer='小周', model_answer='小周。', is_correct=False, status='success')
        original = dict(results=[record], run_type='api', accuracy=0)
        derived = rescore(original, [self.question])
        self.assertEqual(original['results'][0], record)
        self.assertEqual(derived['accuracy'], 0)
        self.assertEqual(derived['normalized_accuracy'], 1)
        self.assertNotIn('raw_answer', derived['results'][0])
        self.assertEqual(derived['report_variant'], 'offline_rescored')

    def test_rescoring_changed_standard_answer_is_rejected(self):
        report = dict(results=[dict(id='one', question=self.question['question'],
                       expected_answer='小吴', model_answer='小吴', is_correct=True)])
        with self.assertRaises(ValueError):
            rescore(report, [self.question])


if __name__ == '__main__':
    unittest.main()
