import json
import unittest
from replay_hybrid_solver import solve_from_model_output, replay


class HybridReplayTests(unittest.TestCase):
    def test_solver_does_not_use_model_final_or_candidate_answers(self):
        data = dict(objects=['甲','乙','丙'], relations=[['甲','乙'],['乙','丙']],
                    order_basis='从早到晚', candidate_answers=['错误'], final_answer='错误')
        question = '对象为甲、乙、丙，到达时间互不相同。按从早到晚排列，排在第2位的对象是哪个？'
        self.assertEqual(solve_from_model_output(json.dumps(data),question)['answer'], '乙')

    def test_opposite_basis_can_be_normalized(self):
        data = dict(objects=['甲','乙','丙'], relations=[['丙','乙'],['乙','甲']], order_basis='从矮到高')
        question = '对象高度互不相同。按从高到低排列，排在第1位的对象是哪个？'
        self.assertEqual(solve_from_model_output(json.dumps(data),question)['answer'], '甲')

    def test_conflict_outside_pair_is_global_conflict(self):
        data = dict(objects=['甲','乙','丙','丁'], relations=[['甲','乙'],['丙','丁'],['丁','丙']], order_basis='从重到轻')
        question = '对象重量互不相同。仅比较甲和乙，哪个更重？'
        self.assertEqual(solve_from_model_output(json.dumps(data),question)['answer'], '条件矛盾')

    def test_unsupported_question_abstains(self):
        data = dict(objects=['甲','乙'], relations=[['甲','乙']], order_basis='从早到晚')
        with self.assertRaises(ValueError):
            solve_from_model_output(json.dumps(data),'甲和乙谁先到？')

    def test_expected_answer_only_changes_grading_not_computed_answer(self):
        data = dict(objects=['甲','乙'], relations=[['甲','乙']], order_basis='从早到晚')
        record = dict(parent_id='one', prompt_arm='off_structured_json', status='success',
                      question='到达时间互不相同。按从早到晚排列，排在第1位的对象是哪个？',
                      raw_answer=json.dumps(data), model_answer='乙', is_correct=False, expected_answer='乙')
        result = replay(dict(run_id='test',results=[record]))
        self.assertEqual(result['cases'][0]['hybrid_answer'],'甲')
        self.assertFalse(result['cases'][0]['hybrid_correct'])


if __name__ == '__main__':
    unittest.main()
