"""规则公开、保留严格成绩；规范化指标不能覆盖严格指标。"""
import unicodedata


def normalize_answer(text):
    # 仅统一Unicode宽度、首尾空白、句末标点，不抽取子串或删除解释。
    return unicodedata.normalize('NFKC', text).strip().rstrip('。.!！?？').strip()


def score_answer(raw_answer, question):
    answer = raw_answer.strip()
    expected = question['answer']
    allowed = set(question.get('verification', {}).get('people', []))
    allowed.update((expected, '无法确定', '条件矛盾'))
    return {
        'raw_answer': raw_answer,
        'model_answer': answer,
        'normalized_answer': normalize_answer(answer),
        'is_correct': answer == expected,
        'normalized_correct': normalize_answer(answer) == normalize_answer(expected),
        'format_valid': answer in allowed,
        'scorer_version': 'exact-plus-normalized-v1',
    }
