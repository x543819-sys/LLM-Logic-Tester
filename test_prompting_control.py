import copy
import io
import json
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest

from build_prompting_control import build_plan
from eval_runner import run_evaluation
from prompting_protocol import ARMS, DIRECT, STRUCTURED, score_json_answer
from prompting_protocol import VERSION
from analyze_prompting_control import analyze
from eval_runner import summarize
from render_prompting_comparison import render


class PromptingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).parent
        self.source = json.loads((self.root / 'datasets/repeat_control.json').read_text(encoding='utf-8'))
        self.trials = build_plan(self.source)
        self.question = copy.deepcopy(next(q for q in self.trials if q['prompt_arm'] == 'off_structured_json'))

    def test_balanced_reproducible_plan_has_identical_question_inputs(self):
        self.assertEqual(len(self.trials), 81)
        self.assertEqual(self.trials, build_plan(self.source))
        self.assertEqual(Counter(q['prompt_arm'] for q in self.trials), {arm: 27 for arm in ARMS})
        sources = {q['id']: q for q in self.source}
        for trial in self.trials:
            source = sources[trial['paired_trial_id']]
            self.assertEqual(trial['question'], source['question'])
            self.assertEqual(trial['answer'], source['answer'])
            self.assertEqual(trial['thinking_mode'], ARMS[trial['prompt_arm']]['thinking'])
        self.assertEqual(ARMS['off_direct_json']['prompt'], ARMS['on_direct_json']['prompt'])
        for question in self.source:
            self.assertNotIn(question['answer'], DIRECT)
            self.assertNotIn(question['answer'], STRUCTURED)

    def test_same_final_field_scoring_across_all_arms(self):
        for arm in ARMS:
            question = dict(self.question, prompt_arm=arm)
            result = score_json_answer(json.dumps({'final_answer': question['answer']}), question)
            self.assertTrue(result['is_correct'])
            self.assertEqual(result['model_answer'], question['answer'])
        self.assertFalse(score_json_answer(json.dumps({'final_answer': self.question['answer']}), self.question)['format_valid'])

    def test_invalid_json_duplicate_keys_and_markdown_not_repaired(self):
        for raw in ('```json\n{"final_answer":"月队"}\n```',
                    '{"final_answer":"月队","final_answer":"星队"}',
                    '{"final_answer":NaN}', '答案是月队', '{"final_answer":123}'):
            with self.subTest(raw=raw):
                result = score_json_answer(raw, self.question)
                self.assertFalse(result['is_correct'])
                self.assertFalse(result['format_valid'])

    def test_correct_final_answer_does_not_hide_incorrect_intermediate_relations(self):
        q = self.question
        data = dict(order_basis='从早到晚', objects=q['verification']['people'], relations=[],
                    candidate_answers=[q['answer']], final_answer=q['answer'])
        result = score_json_answer(json.dumps(data, ensure_ascii=False), q)
        self.assertTrue(result['is_correct'])
        self.assertTrue(result['format_valid'])
        self.assertFalse(result['intermediate_valid'])
        data['relations'] = q['verification']['constraints']
        result = score_json_answer(json.dumps(data, ensure_ascii=False), q)
        self.assertTrue(result['intermediate_valid'])

    def test_invalid_json_is_output_error_not_transport_failure(self):
        q = dict(self.question, prompt_arm='off_direct_json')
        with tempfile.TemporaryDirectory(dir=self.root) as directory, redirect_stdout(io.StringIO()):
            report, _ = run_evaluation([q], lambda _: 'not JSON', directory,
                                      {'run_type': 'mock'}, scorer=score_json_answer)
        self.assertEqual(report['success_count'], 1)
        self.assertEqual(report['failed_count'], 0)
        self.assertEqual(report['results'][0]['scoring_error'], 'InvalidJSON')

    def synthetic_report(self):
        records = []
        for trial in self.trials:
            records.append(dict(id=trial['id'], question=trial['question'], category=trial['category'],
                                expected_answer=trial['answer'], model_answer=trial['answer'],
                                status='success', is_correct=True, prompt_arm=trial['prompt_arm'],
                                thinking_mode=trial['thinking_mode'], parent_id=trial['parent_id'],
                                condition_version=trial['condition_version']))
        return dict(summarize(self.trials, records), results=records, run_type='api', run_id='test',
                    scoring_protocol=VERSION, prompt_templates=ARMS,
                    request_config={'max_tokens': 4096, 'thinking': 'per-trial'})

    def test_matched_cases_exclude_transport_failure_from_all_three_arms(self):
        report = self.synthetic_report()
        report['results'][0].update(status='failed', is_correct=None, model_answer=None)
        result = analyze(report, self.trials)
        self.assertEqual(result['complete_matched_cases'], 26)
        self.assertEqual({value['total'] for value in result['matched_scores'].values()}, {26})
        self.assertTrue(all(value['correct'] == 26 for value in result['matched_scores'].values()))

    def test_invalid_json_remains_an_observed_wrong_answer_in_matched_cases(self):
        report = self.synthetic_report()
        arm = report['results'][0]['prompt_arm']
        report['results'][0].update(is_correct=False, model_answer=None, scoring_error='InvalidJSON')
        result = analyze(report, self.trials)
        self.assertEqual(result['complete_matched_cases'], 27)
        self.assertEqual(result['matched_scores'][arm]['correct'], 26)

    def test_modified_prompt_template_is_rejected(self):
        report = self.synthetic_report()
        report['prompt_templates'] = {}
        with self.assertRaises(ValueError):
            analyze(report, self.trials)

    def test_renderer_rejects_mismatched_run_ids(self):
        with self.assertRaises(ValueError):
            render({'run_id': 'a'}, {'run_id': 'b'}, self.root / 'unexpected.html')


if __name__ == '__main__':
    unittest.main()
