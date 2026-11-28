from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from eval_runner import run_evaluation
from evaluation_types import RequestFailure
from extraction_guard import POLICY
from extraction_protocol import VERSION, PROMPT, extract_and_solve, score_extraction, summarize_extraction
from model_client import make_answerer
from render_extraction_report import render_extraction_report
from run_extraction import main

ROOT = Path(__file__).parent


class ExtractionProtocolTests(unittest.TestCase):
    def setUp(self):
        self.cases = json.loads((ROOT / 'datasets/extraction_demo.json').read_text(encoding='utf-8'))
        self.item = deepcopy(self.cases[0])
        self.data = self.item['demo_response']

    def solve(self, data=None, text=None):
        return extract_and_solve(json.dumps(self.data if data is None else data, ensure_ascii=False),
                                 self.item['question'] if text is None else text)

    def test_valid_extract_is_solved_without_model_final_answer(self):
        result = self.solve()
        self.assertEqual((result['status'], result['answer']), ('answered', '乙'))
        for field in ('format_valid', 'objects_valid', 'relations_valid', 'evidence_valid', 'query_valid'):
            self.assertTrue(result[field])
        self.assertNotIn('final_answer', self.data)

    def test_demonstration_separates_three_review_reasons_and_global_conflict(self):
        outputs = {q['id']: extract_and_solve(json.dumps(q['demo_response']), q['question'])
                   for q in self.cases if 'demo_response' in q}
        self.assertFalse(outputs['demo_missing_relation']['relations_valid'])
        self.assertFalse(outputs['demo_wrong_query']['query_valid'])
        self.assertTrue(outputs['demo_wrong_query']['evidence_valid'])
        self.assertFalse(outputs['demo_bad_evidence']['evidence_valid'])
        self.assertTrue(outputs['demo_bad_evidence']['relations_valid'])
        for name in ('missing_relation', 'wrong_query', 'bad_evidence'):
            self.assertEqual(outputs['demo_' + name]['status'], 'needs_review')
            self.assertIsNone(outputs['demo_' + name]['answer'])
        self.assertEqual(outputs['demo_conflict']['answer'], '条件矛盾')

    def test_wrong_relation_with_a_real_quote_cannot_pass(self):
        self.data['relations'][0].update(before='乙', after='甲')
        result = self.solve()
        self.assertFalse(result['relations_valid'])
        self.assertFalse(result['evidence_valid'])
        self.assertIsNone(result['answer'])

    def test_quote_must_belong_to_its_relation_and_index(self):
        # All edges and all literal quotes are present, but they are paired incorrectly.
        self.data['relations'][0]['evidence'], self.data['relations'][1]['evidence'] = (
            self.data['relations'][1]['evidence'], self.data['relations'][0]['evidence'])
        result = self.solve()
        self.assertTrue(result['relations_valid'])
        self.assertFalse(result['evidence_valid'])
        self.assertEqual(result['status'], 'needs_review')

    def test_duplicate_indices_cannot_hide_missing_condition_coverage(self):
        self.data['relations'][1]['condition_index'] = 1
        self.assertFalse(self.solve()['evidence_valid'])

    def test_relation_output_order_can_change_if_original_indices_are_preserved(self):
        self.data['relations'].reverse()
        self.assertEqual(self.solve()['answer'], '乙')

    def test_declared_opposite_basis_is_normalized_with_quotes_preserved(self):
        self.data['order_basis'] = '从晚到早'
        for relation in self.data['relations']:
            relation['before'], relation['after'] = relation['after'], relation['before']
        self.assertEqual(self.solve()['answer'], '乙')

    def test_height_and_weight_forward_inverse_comparisons(self):
        for attribute, inverse, basis in [('高度', '矮', '从高到低'), ('重量', '轻', '从重到轻')]:
            with self.subTest(attribute=attribute):
                text = self.item['question'].replace('到达时间', attribute).replace('晚到', inverse).replace('从早到晚', basis)
                data = deepcopy(self.data)
                data['order_basis'] = basis
                for r in data['relations']:
                    r['evidence'] = r['evidence'].replace('晚到', inverse)
                data['query']['evidence'] = data['query']['evidence'].replace('从早到晚', basis)
                self.assertEqual(self.solve(data, text)['answer'], '乙')

    def test_pair_query_uses_extracted_pair_and_full_global_constraints(self):
        query = '仅比较甲和乙，哪个更早到？'
        text = f'对象为甲、乙、丙，它们的到达时间互不相同。条件：甲比乙早到。{query}{POLICY}'
        data = dict(order_basis='从早到晚', objects=['甲', '乙', '丙'],
                    relations=[dict(condition_index=1, before='甲', after='乙', evidence='甲比乙早到')],
                    query=dict(target_position=None, target_pair=['甲', '乙'], evidence=query))
        self.assertEqual(self.solve(data, text)['answer'], '甲')
        data['query']['target_pair'] = ['甲', '丙']
        result = self.solve(data, text)
        self.assertFalse(result['query_valid'])
        self.assertIsNone(result['answer'])

    def test_nonunique_position_is_a_valid_answer_not_a_format_failure(self):
        self.data['relations'] = self.data['relations'][:1]
        text = self.item['question'].replace('；丙比乙晚到', '')
        result = self.solve(text=text)
        self.assertEqual(result['answer'], '无法确定')
        self.assertTrue(result['format_valid'])

    def test_forbidden_final_fields_and_missing_fields_reject_schema(self):
        for key in ('final_answer', 'candidate_answers', 'explanation'):
            with self.subTest(key=key):
                extra = dict(self.data, **{key: '乙'})
                self.assertFalse(self.solve(extra)['format_valid'])
        for field in ('query', 'objects', 'relations', 'order_basis'):
            missing = deepcopy(self.data)
            missing.pop(field)
            self.assertFalse(self.solve(missing)['format_valid'])

    def test_booleans_and_ambiguous_queries_are_not_integer_positions(self):
        for value in (True, 0, 4, '2'):
            with self.subTest(value=value):
                data = deepcopy(self.data)
                data['query']['target_position'] = value
                self.assertFalse(self.solve(data)['format_valid'])
        self.data['query']['target_pair'] = ['甲', '乙']
        self.assertFalse(self.solve()['format_valid'])

    def test_bad_relation_shapes_do_not_crash(self):
        for change in (dict(condition_index=True), dict(condition_index=0), dict(before='未知'),
                       dict(evidence=''), dict(evidence=None)):
            with self.subTest(change=change):
                data = deepcopy(self.data)
                data['relations'][0].update(change)
                self.assertFalse(self.solve(data)['format_valid'])

    def test_standard_json_required(self):
        for raw in ('{"objects":[],"objects":[]}', '{"x":NaN}', '[]', None, '```json\n{}\n```'):
            with self.subTest(raw=raw):
                result = extract_and_solve(raw, self.item['question'])
                self.assertIsNone(result['answer'])
                self.assertFalse(result['format_valid'])

    def test_unsupported_source_never_falls_back_to_model_relations(self):
        result = self.solve(text=self.item['question'].replace('乙比甲晚到', '乙不比甲早到'))
        self.assertEqual(result['status'], 'needs_review')
        self.assertIsNone(result['answer'])
        self.assertIsNone(result['relations_valid'])

    def test_labels_only_change_posthoc_score(self):
        raw = json.dumps(self.data)
        original = score_extraction(raw, self.item)
        changed = dict(self.item, answer='错误', verification={'constraints': [['不存在', '对象']]})
        poisoned = score_extraction(raw, changed)
        self.assertEqual(original['extraction'], poisoned['extraction'])
        self.assertEqual(original['model_answer'], poisoned['model_answer'])
        self.assertTrue(original['is_correct'])
        self.assertFalse(poisoned['is_correct'])

    def test_real_adapter_sends_only_text_not_labels_or_fixture(self):
        sdk = ModuleType('openai')
        sdk.APIError = type('APIError', (Exception,), {})
        client = MagicMock()
        sdk.OpenAI = MagicMock(return_value=client)
        client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(finish_reason='stop', message=SimpleNamespace(content=json.dumps(self.data)))],
            model='test-model', usage=None)
        with patch.dict('sys.modules', {'openai': sdk}):
            make_answerer('offline-placeholder', PROMPT, max_tokens=4096)(self.item)
        args = client.chat.completions.create.call_args.kwargs
        self.assertEqual(args['messages'], [{'role': 'system', 'content': PROMPT},
                                            {'role': 'user', 'content': self.item['question']}])
        self.assertEqual(args['extra_body']['thinking']['type'], 'disabled')


class ExtractionIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(self.directory.cleanup)
        self.folder = Path(self.directory.name)
        self.cases = json.loads((ROOT / 'datasets/extraction_demo.json').read_text(encoding='utf-8'))

    def test_default_cli_is_offline_and_splits_all_statuses(self):
        with patch('run_extraction.make_answerer', side_effect=AssertionError('network adapter must not be created')):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(['--report-dir', str(self.folder), '--html-report']), 0)
        report_path = next(self.folder.glob('results_*.json'))
        report = json.loads(report_path.read_text(encoding='utf-8'))
        stats = summarize_extraction(report)
        self.assertEqual(report['run_type'], 'mock')
        self.assertEqual((stats['total'], stats['answered'], stats['needs_review'], stats['request_failed']), (6, 2, 3, 1))
        self.assertEqual(stats['correct'], 2)
        self.assertEqual(stats['coverage'], 2/6)
        self.assertEqual(stats['checks']['evidence_valid']['passed'], 3)
        html = report_path.with_suffix('.html').read_text(encoding='utf-8')
        self.assertIn('固定模拟输出演示', html)
        self.assertIn('data-status="request_failed"', html)
        self.assertIn('data-status="needs_review"', html)

    def test_check_only_validates_existing_twelve_without_adapter(self):
        with patch('run_extraction.make_answerer', side_effect=AssertionError('no adapter')):
            with redirect_stdout(io.StringIO()) as stream:
                self.assertEqual(main(['--check-only']), 0)
        self.assertIn('12题', stream.getvalue())

    def test_api_mode_rejects_mock_fixture_before_creating_adapter(self):
        with patch('run_extraction.make_answerer') as adapter:
            with redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(ValueError, '模拟fixture'):
                    main(['--api', '--dataset', str(ROOT / 'datasets/extraction_demo.json')])
        adapter.assert_not_called()

    def test_resume_keeps_review_and_failure_without_reissuing_them(self):
        cases = self.cases[1:4]  # Review, failed request, then remaining valid work.
        metadata = dict(run_type='mock', scoring_protocol=VERSION, prompt=PROMPT)
        calls = []
        def first(q):
            calls.append(q['id'])
            if len(calls) == 2:
                raise RequestFailure('SimulatedAuthFailure', fatal=True)
            return json.dumps(q['demo_response'])
        with redirect_stdout(io.StringIO()):
            partial, path = run_evaluation(cases, first, self.folder, metadata, scorer=score_extraction)
        self.assertEqual(len(partial['results']), 2)
        later = []
        def resume(q):
            later.append(q['id'])
            return json.dumps(q['demo_response'])
        with redirect_stdout(io.StringIO()):
            report, _ = run_evaluation(cases, resume, self.folder, metadata, resume_from=path, scorer=score_extraction)
        self.assertEqual(later, [cases[2]['id']])
        stats = summarize_extraction(report)
        self.assertEqual((stats['needs_review'], stats['request_failed'], stats['answered'], stats['pending']), (2, 1, 0, 0))

    def test_html_escapes_raw_evidence_and_handles_no_success(self):
        record = dict(id='<script>x</script>', category='顺序推理', question='<b>untrusted</b>',
                      expected_answer='乙', model_answer=None, status='failed', error_type='SimulatedTimeout')
        report = dict(total=2, run_type='mock', run_id='test', results=[record])
        path = render_extraction_report(report, self.folder / 'report.html')
        html = path.read_text(encoding='utf-8')
        self.assertNotIn('<script>x</script>', html)
        self.assertIn('&lt;script&gt;x&lt;/script&gt;', html)
        self.assertIn('&lt;b&gt;untrusted&lt;/b&gt;', html)
        stats = summarize_extraction(report)
        self.assertEqual(stats['pending'], 1)
        self.assertIsNone(stats['accuracy_on_answered'])
        self.assertIsNone(stats['checks']['query_valid']['pass_over_success'])


if __name__ == '__main__':
    unittest.main()
