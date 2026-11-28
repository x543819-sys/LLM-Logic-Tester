import io
import json
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path
import unittest

from analyze_prompting_control import analyze
from build_fresh_validation import build_questions, build_trials, audit_novelty, signature
from check_dataset import check_dataset
from eval_runner import summarize
from prompting_protocol import ARMS, VERSION


class FreshValidationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).parent
        self.questions = build_questions()
        self.trials = build_trials(self.questions)

    def test_manual_answers_and_balanced_domains_verified(self):
        with redirect_stdout(io.StringIO()):
            checked = check_dataset(self.questions, require_verification=True)
        self.assertEqual(checked, {'checked': 12, 'skipped': 0})
        self.assertEqual(Counter(q['category'] for q in self.questions), {'顺序推理':4,'条件不足':4,'条件矛盾':4})
        self.assertEqual(Counter(q['domain'] for q in self.questions), {'arrival':4,'height':4,'weight':4})

    def test_same_questions_for_three_arms_and_reproducible_order(self):
        self.assertEqual(self.trials, build_trials(self.questions))
        self.assertEqual(len({q['id'] for q in self.trials}), 36)
        source = {q['id']: q for q in self.questions}
        for trial in self.trials:
            for field in ('question','answer','verification'):
                self.assertEqual(trial[field], source[trial['parent_id']][field])

    def test_prompt_templates_unchanged_from_previous_experiment(self):
        frozen = json.loads((self.root/'experiments/prompting_v1_20261128.json').read_text(encoding='utf-8'))
        self.assertEqual(ARMS, frozen['prompt_templates'])

    def test_canonical_audit_detects_renaming_and_redundant_edges(self):
        a = {'verification': {'people':['A','B','C'], 'constraints':[['A','B'],['B','C']], 'target_position':2}}
        b = {'verification': {'people':['Z','X','Y'], 'constraints':[['X','Y'],['Y','Z'],['X','Z']], 'target_position':2}}
        self.assertEqual(signature(a), signature(b))
        b['verification']['target_position'] = 1
        self.assertNotEqual(signature(a), signature(b))

    def test_no_graph_query_duplicates_in_fresh_and_previous_sets(self):
        previous = json.loads((self.root/'questions.json').read_text(encoding='utf-8'))
        previous += json.loads((self.root/'datasets/test.json').read_text(encoding='utf-8'))
        self.assertEqual(audit_novelty(self.questions, previous)['constraint_graph_query_duplicates'], 0)

    def test_analysis_uses_twelve_distinct_matched_cases_and_actual_category_counts(self):
        records = [dict(id=q['id'], category=q['category'], question=q['question'], expected_answer=q['answer'],
                        parent_id=q['parent_id'], condition_version='fresh', prompt_arm=q['prompt_arm'],
                        thinking_mode=q['thinking_mode'], model_answer=q['answer'], is_correct=True, status='success')
                   for q in self.trials]
        report = dict(summarize(self.trials, records), run_id='test', run_type='api', results=records,
                      dataset_split='fresh', scoring_protocol=VERSION, prompt_templates=ARMS,
                      request_config={'thinking':'per-trial','max_tokens':4096})
        result = analyze(report, self.trials)
        self.assertEqual(result['base_question_count'], 12)
        self.assertEqual(result['complete_matched_cases'], 12)
        for arm in ARMS:
            self.assertEqual(result['matched_scores'][arm]['total'], 12)
            self.assertEqual({r['total'] for r in result['arms'][arm]['family_accuracy'].values()}, {1})
            self.assertEqual({r['total'] for r in result['arms'][arm]['domain_accuracy'].values()}, {4})


if __name__ == '__main__':
    unittest.main()
