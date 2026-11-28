import io
import json
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from check_dataset import check_dataset
from verify_order import verify_order

BASE = Path(__file__).parent


class DatasetTests(unittest.TestCase):
    def read(self, relative):
        return json.loads((BASE / relative).read_text(encoding='utf-8'))

    def test_all_dev_answers_verified(self):
        with redirect_stdout(io.StringIO()):
            result = check_dataset(self.read('questions.json'), require_verification=True)
        self.assertEqual(result, {'checked': 8, 'skipped': 0})

    def test_all_test_answers_verified_and_balanced(self):
        questions = self.read('datasets/test.json')
        with redirect_stdout(io.StringIO()):
            result = check_dataset(questions, require_verification=True)
        self.assertEqual(result, {'checked': 12, 'skipped': 0})
        self.assertEqual(Counter(q['category'] for q in questions),
                         {'顺序推理': 4, '条件不足': 4, '条件矛盾': 4})

    def test_no_exact_id_or_text_overlap(self):
        dev, test = self.read('questions.json'), self.read('datasets/test.json')
        for field in ('id', 'question'):
            self.assertFalse({q[field] for q in dev} & {q[field] for q in test})

    def test_partial_order_can_have_unique_queried_position(self):
        result = verify_order(['A', 'B', 'C', 'D'],
                              [['A', 'B'], ['B', 'C'], ['B', 'D']], 2)
        self.assertEqual(result['valid_order_count'], 2)
        self.assertEqual(result['answer'], 'B')

    def test_pair_query_ignores_other_unfixed_positions(self):
        result = verify_order(['A', 'B', 'C'], [['A', 'B']], target_pair=['B', 'A'])
        self.assertEqual(result['valid_order_count'], 3)
        self.assertEqual(result['answer'], 'A')

    def test_pair_query_with_insufficient_conditions(self):
        result = verify_order(['A', 'B', 'C'], [['A', 'C'], ['B', 'C']],
                              target_pair=['A', 'B'])
        self.assertEqual(result['answer'], '无法确定')
        self.assertEqual(result['possible_answers'], ['A', 'B'])

    def test_global_cycle_overrides_locally_known_pair(self):
        result = verify_order(['A', 'B', 'C', 'D'],
                              [['A', 'B'], ['B', 'A'], ['C', 'D']], target_pair=['C', 'D'])
        self.assertEqual(result['answer'], '条件矛盾')

    def test_invalid_queries_and_large_inputs_rejected(self):
        invalid = [
            dict(people=['A', 'B'], constraints=[], target_position=1, target_pair=['A', 'B']),
            dict(people=['A', 'B'], constraints=[]),
            dict(people=['A', 'B'], constraints=[], target_position=True),
            dict(people=['A', 'B'], constraints=[], target_pair=['A', 'A']),
            dict(people=['A', 'B'], constraints=[['C', 'A']], target_position=1),
            dict(people=list('ABCDEFGHI'), constraints=[], target_position=1),
        ]
        for kwargs in invalid:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                verify_order(**kwargs)

    def test_strict_mode_rejects_missing_verification(self):
        question = dict(id='x', question='题', category='顺序推理', answer='A')
        with self.assertRaises(ValueError):
            check_dataset([question], require_verification=True)

    def test_bad_standard_answer_and_category_rejected(self):
        for field, value in [('answer', '错误答案'), ('category', '条件不足')]:
            question = self.read('questions.json')[0]
            question[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_dataset([question], require_verification=True)

    def test_test_split_cli_labels_mock_report(self):
        import main
        with tempfile.TemporaryDirectory(dir=BASE) as directory:
            with patch('sys.argv', ['main.py', '--split', 'test', '--demo', '--report-dir', directory]), \
                    patch.dict('sys.modules', {'openai': None}), \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(main.main(), 0)
            path = next(Path(directory).glob('results_*.json'))
            report = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(report['dataset_split'], 'test')
            self.assertEqual(report['run_type'], 'mock')
            self.assertEqual(report['total'], 12)
            self.assertEqual(report['dataset_check']['checked'], 12)


if __name__ == '__main__':
    unittest.main()
