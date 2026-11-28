import copy
import io
import json
import unittest
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path
from build_order_variants import build_variants
from check_dataset import check_dataset
from analyze_order_robustness import analyze


class VariantTests(unittest.TestCase):
    def setUp(self):
        self.questions = json.loads((Path(__file__).parent / 'datasets/test.json').read_text(encoding='utf-8'))
        self.original = copy.deepcopy(self.questions)
        self.variants = build_variants(self.questions)

    def test_deterministic_without_mutating_source(self):
        self.assertEqual(self.variants, build_variants(self.questions))
        self.assertEqual(self.questions, self.original)

    def test_unique_variants_and_two_condition_limit(self):
        self.assertEqual(len(self.variants), 23)
        counts = Counter(v['parent_id'] for v in self.variants)
        self.assertEqual(counts['test_005'], 1)
        for question in self.questions:
            texts = [v['question'] for v in self.variants if v['parent_id'] == question['id']]
            self.assertEqual(len(texts), len(set(texts)))
            self.assertNotIn(question['question'], texts)

    def test_only_condition_order_changes(self):
        sources = {q['id']: q for q in self.questions}
        for variant in self.variants:
            original = sources[variant['parent_id']]
            for field in ('answer', 'category'):
                self.assertEqual(original[field], variant[field])
            before, after = [q['question'].split('给定条件：', 1) for q in (original, variant)]
            self.assertEqual(before[0], after[0])
            before_conditions, before_suffix = before[1].split('。', 1)
            after_conditions, after_suffix = after[1].split('。', 1)
            self.assertEqual(before_suffix, after_suffix)
            self.assertEqual(Counter(before_conditions.split('；')), Counter(after_conditions.split('；')))
            for field in ('people', 'target_position', 'target_pair'):
                self.assertEqual(original['verification'].get(field), variant['verification'].get(field))

    def test_all_variant_standard_answers_verified(self):
        with redirect_stdout(io.StringIO()):
            checked = check_dataset(self.variants, require_verification=True)
        self.assertEqual(checked, {'checked': 23, 'skipped': 0})

    def reports(self):
        config = dict(run_type='api', model='test-model', prompt_version='v2', prompt='fixed',
                      request_config={}, dataset_sha256='source', accuracy=0)
        base = dict(config, run_id='base', results=[dict(id='p', status='success',
                    model_answer='错误', expected_answer='正确', is_correct=False)])
        changed = dict(config, run_id='changed', results=[dict(id='v', status='success',
                       model_answer='错误', expected_answer='正确', is_correct=False)])
        variants = [dict(id='v', parent_id='p', answer='正确', category='顺序推理', parent_dataset_sha256='source')]
        return base, changed, variants

    def test_consistently_wrong_is_not_robustly_correct(self):
        result = analyze(*self.reports())
        self.assertEqual(result['consistent_families'], 1)
        self.assertEqual(result['all_correct_families'], 0)

    def test_failed_request_is_not_counted_as_answer_change(self):
        base, changed, variants = self.reports()
        changed['results'][0].update(status='failed', model_answer=None, is_correct=None)
        result = analyze(base, changed, variants)
        self.assertEqual(result['comparable_families'], 0)
        self.assertEqual(result['successful_pairs'], 0)
        self.assertIsNone(result['cases'][0]['answers_changed'])

    def test_config_mismatch_rejected(self):
        base, changed, variants = self.reports()
        changed['prompt'] = 'changed'
        with self.assertRaises(ValueError):
            analyze(base, changed, variants)


if __name__ == '__main__':
    unittest.main()
