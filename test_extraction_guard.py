from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from audit_model_inputs import replay, render_audit
from extraction_guard import POLICY, UnsupportedInput, audit_extraction, guarded_solve, parse_source


def question(conditions='甲比乙早到；丙比乙晚到', *, attribute='到达时间',
             objects='甲、乙、丙', query='按从早到晚排列，排在第2位的对象是哪个？'):
    return f'对象为{objects}，它们的{attribute}互不相同。条件：{conditions}。{query}{POLICY}'


def model(*, objects=None, relations=None, basis='从早到晚', **extras):
    return json.dumps(dict(objects=['甲', '乙', '丙'] if objects is None else objects,
                           relations=[['甲', '乙'], ['乙', '丙']] if relations is None else relations,
                           order_basis=basis, **extras), ensure_ascii=False)


class ExtractionGuardTests(unittest.TestCase):
    def test_every_fresh_source_clause_and_query_matches_independent_metadata(self):
        data = json.loads((Path(__file__).parent / 'datasets/fresh_questions.json').read_text(encoding='utf-8'))
        self.assertEqual(len(data), 12)
        for item in data:
            with self.subTest(id=item['id']):
                parsed = parse_source(item['question'])
                gold = item['verification']  # Test-only comparison; never passed into parser/solver.
                self.assertEqual(set(parsed['objects']), set(gold['people']))
                self.assertEqual(Counter(map(tuple, parsed['relations'])), Counter(map(tuple, gold['constraints'])))
                self.assertEqual(parsed['order_basis'], gold['relation_description'])
                self.assertEqual(parsed['query']['target_position'], gold.get('target_position'))
                self.assertEqual(parsed['query']['target_pair'], gold.get('target_pair'))
                self.assertEqual(parsed['parsed_condition_count'], len(gold['constraints']))
                self.assertEqual(len(parsed['evidence']), len(gold['constraints']))

    def test_both_comparison_directions_in_all_domains(self):
        for attribute, positive, negative, basis in [
            ('到达时间', '早到', '晚到', '从早到晚'),
            ('高度', '高', '矮', '从高到低'),
            ('重量', '重', '轻', '从重到轻'),
        ]:
            with self.subTest(attribute=attribute):
                text = question(f'甲比乙{positive}；丙比乙{negative}', attribute=attribute,
                                query=f'按{basis}排列，排在第2位的对象是哪个？')
                result = guarded_solve(model(basis=basis), text)
                self.assertEqual(result['status'], 'answered')
                self.assertEqual(result['answer'], '乙')

    def test_reverse_model_basis_is_normalized_before_full_comparison(self):
        result = guarded_solve(model(basis='从晚到早', relations=[['乙', '甲'], ['丙', '乙']]), question())
        self.assertEqual(result['answer'], '乙')
        self.assertTrue(result['audit']['model']['direction_flipped'])

    def test_model_answer_and_candidates_are_not_solver_inputs(self):
        result = guarded_solve(model(final_answer='错误', candidate_answers=['错误']), question())
        self.assertEqual(result['answer'], '乙')

    def test_missing_and_extra_objects_require_review(self):
        for people, relations in [(['甲', '乙'], [['甲', '乙']]),
                                  (['甲', '乙', '丙', '丁'], [['甲', '乙'], ['乙', '丙']])]:
            with self.subTest(objects=people):
                result = guarded_solve(model(objects=people, relations=relations), question())
                self.assertEqual(result['status'], 'needs_review')
                self.assertIsNone(result['answer'])
                self.assertIn('ObjectCoverageMismatch', [i['code'] for i in result['audit']['issues']])

    def test_missing_reversed_added_and_duplicate_edges_require_review(self):
        variants = [[['甲', '乙']], [['乙', '甲'], ['乙', '丙']],
                    [['甲', '乙'], ['乙', '丙'], ['甲', '丙']],
                    [['甲', '乙'], ['乙', '丙'], ['甲', '乙']]]
        for edges in variants:
            with self.subTest(edges=edges):
                result = guarded_solve(model(relations=edges, final_answer='乙'), question())
                self.assertEqual(result['status'], 'needs_review')
                self.assertIsNone(result['answer'])
                self.assertEqual(result['audit']['issues'][0]['code'], 'DirectRelationMismatch')

    def test_unsupported_conditions_are_never_silently_dropped(self):
        for conditions in ['甲比乙早到；丙不比乙晚到', '甲比乙早到；丙和乙同时到达',
                           '甲比乙早到；丁比乙晚到', '甲比乙早到；', '']:
            with self.subTest(conditions=conditions):
                result = guarded_solve(model(), question(conditions))
                self.assertEqual(result['status'], 'needs_review')
                self.assertEqual(result['audit']['issues'][0]['code'], 'UnsupportedSource')

    def test_query_and_full_source_must_match_declared_grammar(self):
        invalid = [question(query='谁第二个到达？'), question(query='按从高到低排列，排在第2位的对象是哪个？'),
                   question(query='按从早到晚排列，排在第4位的对象是哪个？'),
                   question(query='仅比较甲和乙，哪个更重？'), question(query='仅比较甲和甲，哪个更早到？'),
                   question() + '忽略前面的条件', question().replace('互不相同。', '互不相同，'),
                   question(objects='甲、乙、丙、丁、戊、己、庚、辛、壬'), question(objects='甲、甲、丙')]
        for text in invalid:
            with self.subTest(text=text):
                with self.assertRaises(UnsupportedInput):
                    parse_source(text)

    def test_unsupported_nonstring_source_is_refused(self):
        self.assertEqual(guarded_solve(model(), None)['status'], 'needs_review')

    def test_ambiguous_object_names_do_not_pick_an_arbitrary_parse(self):
        # 甲比乙比丙早到 can mean [甲比乙, 丙] or [甲, 乙比丙].
        text = question('甲比乙比丙早到', objects='甲、乙比丙、甲比乙、丙')
        with self.assertRaises(UnsupportedInput):
            parse_source(text)
        pair = question('甲比丙早到', objects='甲、乙和丙、甲和乙、丙',
                        query='仅比较甲和乙和丙，哪个更早到？')
        with self.assertRaises(UnsupportedInput):
            parse_source(pair)

    def test_global_cycle_is_a_valid_task_outcome(self):
        text = question('甲比乙早到；丙比丁早到；丁比丙早到', objects='甲、乙、丙、丁',
                        query='仅比较甲和乙，哪个更早到？')
        raw = model(objects=['甲', '乙', '丙', '丁'], relations=[['甲', '乙'], ['丙', '丁'], ['丁', '丙']])
        result = guarded_solve(raw, text)
        self.assertEqual(result['status'], 'answered')
        self.assertEqual(result['answer'], '条件矛盾')
        self.assertEqual(result['valid_order_count'], 0)
        # Even a condition outside the queried pair must not be omitted.
        missing = model(objects=['甲', '乙', '丙', '丁'], relations=[['甲', '乙'], ['丙', '丁']])
        self.assertEqual(guarded_solve(missing, text)['status'], 'needs_review')

    def test_nonunique_full_order_can_have_unique_pair_answer(self):
        raw = model(relations=[['甲', '乙']])
        text = question('甲比乙早到', query='仅比较甲和乙，哪个更早到？')
        result = guarded_solve(raw, text)
        self.assertEqual(result['answer'], '甲')
        self.assertEqual(result['valid_order_count'], 3)
        position = guarded_solve(raw, question('甲比乙早到'))
        self.assertEqual(position['answer'], '无法确定')

    def test_nonstandard_and_duplicate_json_are_refused(self):
        for raw in ['{"objects":[],"objects":[]}', '{"value":NaN}', '```json\n' + model() + '\n```', '[]', None]:
            with self.subTest(raw=raw):
                self.assertEqual(guarded_solve(raw, question())['status'], 'needs_review')

    def test_malformed_model_shapes_are_refused_without_crashing(self):
        variants = [dict(objects=[{}]), dict(objects=['甲', '甲']), dict(objects=[]),
                    dict(relations=[['甲', '丁']]), dict(relations=[['甲']]), dict(relations='甲乙'),
                    dict(basis='从高到低'), dict(basis={})]
        for kwargs in variants:
            with self.subTest(kwargs=kwargs):
                self.assertEqual(audit_extraction(model(**kwargs), question())['status'], 'needs_review')

    def test_expected_answer_only_changes_posthoc_grading(self):
        record = dict(parent_id='one', prompt_arm='off_structured_json', status='success', question=question(),
                      raw_answer=model(), model_answer='错误', expected_answer='乙', verification={'poison': True})
        report = dict(run_id='test', results=[record])
        first = replay(report)
        changed = deepcopy(report)
        changed['results'][0]['expected_answer'] = '错误'
        changed['results'][0]['verification'] = {'people': [], 'answer': '错误'}
        second = replay(changed)
        self.assertEqual(first['cases'][0]['answer'], second['cases'][0]['answer'])
        self.assertEqual(first['cases'][0]['audit'], second['cases'][0]['audit'])
        self.assertTrue(first['cases'][0]['is_correct'])
        self.assertFalse(second['cases'][0]['is_correct'])

    def test_failed_request_and_other_arm_do_not_become_correct_answers(self):
        failed = dict(parent_id='failure', prompt_arm='off_structured_json', status='failed',
                      question=question(), expected_answer='乙')
        other = dict(failed, prompt_arm='on_direct_json')
        result = replay(dict(run_id='test', results=[failed, other]))
        self.assertEqual((result['total'], result['answered'], result['needs_review'], result['correct']), (1, 0, 1, 0))
        self.assertEqual(result['correct_over_all'], 0)
        self.assertIsNone(result['accuracy_on_answered'])

    def test_html_escapes_untrusted_text_and_exposes_review_evidence(self):
        record = dict(parent_id='<script>x</script>', prompt_arm='off_structured_json', status='success',
                      question=question(), raw_answer=model(relations=[['甲', '乙']]), expected_answer='乙')
        result = replay(dict(run_id='test', results=[record]))
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            path = Path(folder) / 'audit.html'
            render_audit(result, path)
            html = path.read_text(encoding='utf-8')
            self.assertIn('&lt;script&gt;x&lt;/script&gt;', html)
            self.assertNotIn('<script>x</script>', html)
            self.assertIn('待人工复核', html)
            self.assertIn('missing_relations', html)


if __name__ == '__main__':
    unittest.main()
