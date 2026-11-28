import copy
import io
import json
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path
import unittest

from analyze_repeat_control import analyze
from build_repeat_control import build_trials, SELECTED
from check_dataset import check_dataset
from eval_runner import summarize


class RepeatControlTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).parent / 'datasets'
        originals = json.loads((root / 'test.json').read_text(encoding='utf-8'))
        variants = json.loads((root / 'test_order_variants.json').read_text(encoding='utf-8'))
        self.sources = {q['id']: q for q in originals + variants}
        self.trials = build_trials(originals, variants)
        self.originals, self.variants = originals, variants

    def report(self):
        records = [dict(id=q['id'], category=q['category'], question=q['question'],
                        expected_answer=q['answer'], status='success', model_answer=q['answer'],
                        is_correct=True) for q in self.trials]
        summary = summarize(self.trials, records)
        return dict(summary, results=records, run_id='test', run_type='api', dataset_split='repeat')

    def test_plan_has_three_repetitions_per_cell_and_is_deterministic(self):
        self.assertEqual(len(self.trials), 27)
        self.assertEqual(len({q['id'] for q in self.trials}), 27)
        counts = Counter((q['parent_id'], q['condition_version']) for q in self.trials)
        self.assertEqual(len(counts), 9)
        self.assertEqual(set(counts.values()), {3})
        self.assertEqual(self.trials, build_trials(self.originals, self.variants))
        self.assertEqual({q['parent_id'] for q in self.trials}, set(SELECTED))

    def test_repetition_preserves_exact_model_inputs_and_answers(self):
        for trial in self.trials:
            source = self.sources[trial['source_id']]
            self.assertEqual(trial['question'], source['question'])
            self.assertEqual(trial['answer'], source['answer'])
            self.assertEqual(trial['verification'], source['verification'])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(check_dataset(self.trials, require_verification=True)['checked'], 27)

    def test_no_disagreement_for_identical_successful_answers(self):
        result = analyze(self.report(), self.trials)
        self.assertEqual(result['within_text_disagreement'], dict(different=0, pairs=27, rate=0))
        self.assertEqual(result['between_order_disagreement'], dict(different=0, pairs=81, rate=0))

    def test_single_changed_repeat_affects_within_and_cross_statistics(self):
        report = self.report()
        report['results'][0].update(model_answer='不同回答', is_correct=False)
        result = analyze(report, self.trials)
        self.assertEqual(result['within_text_disagreement']['different'], 2)
        self.assertEqual(result['between_order_disagreement']['different'], 6)
        self.assertEqual(result['variable_cells'], 1)

    def test_order_specific_difference_without_same_text_variability(self):
        report = self.report()
        for trial, record in zip(self.trials, report['results']):
            if trial['parent_id'] == 'test_001' and trial['condition_version'] == 'original':
                record.update(model_answer='不同回答', is_correct=False)
        result = analyze(report, self.trials)
        self.assertEqual(result['within_text_disagreement']['different'], 0)
        self.assertEqual(result['between_order_disagreement']['different'], 18)

    def test_failed_requests_excluded_from_answer_pairing(self):
        report = self.report()
        report['results'][0].update(status='failed', model_answer=None, is_correct=None)
        result = analyze(report, self.trials)
        self.assertEqual(result['within_text_disagreement']['pairs'], 25)
        self.assertEqual(result['between_order_disagreement']['pairs'], 75)
        self.assertEqual(result['within_text_disagreement']['different'], 0)


if __name__ == '__main__':
    unittest.main()
