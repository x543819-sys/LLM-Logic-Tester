"""三组提示词与统一最终字段评分，实验前固定。"""
import json
from collections import Counter
from scoring import normalize_answer
from verify_order import verify_order

VERSION = 'json-comparison-v1'
COMMON = (
    '你是顺序约束求解助手。仅依据题目给定条件，不自行补充关系。'
    '注意比较方向，整合全部条件及其传递关系。完整顺序不唯一时，所问位置或比较结果仍可能唯一。'
    '只有条件不能同时满足时才回答条件矛盾；所问答案有多个可能值时回答无法确定；'
    '答案唯一时回答对应对象名称。'
)
DIRECT = COMMON + '只输出一个JSON对象，且仅包含final_answer字段，其值为最终答案字符串。不要输出解释、Markdown或其他字段。'
STRUCTURED = COMMON + (
    '请先整理可核验的约束结构，再填写最终答案。只输出一个JSON对象，字段按下列顺序排列：'
    'order_basis：排序方向，例如从早到晚；'
    'objects：全部对象名称组成的字符串数组；'
    'relations：题目直接给出的约束，每条为[排在前的对象,排在后的对象]，不添加传递关系或其他条件；'
    'candidate_answers：满足全部条件时，题目所问答案的所有可能取值，使用不重复的字符串数组，条件矛盾时为空数组；'
    'final_answer：最终答案字符串。'
    '不要把完整顺序不唯一当作所问答案不唯一，也不要把暂时排不出顺序当作条件矛盾。'
    '不要添加Markdown、JSON外的解释或其他字段。'
)
ARMS = {
    'off_direct_json': {'thinking': 'disabled', 'prompt': DIRECT},
    'off_structured_json': {'thinking': 'disabled', 'prompt': STRUCTURED},
    'on_direct_json': {'thinking': 'enabled', 'prompt': DIRECT},
}


def prompt_for(question):
    if ARMS[question['prompt_arm']]['thinking'] != question['thinking_mode']:
        raise ValueError('提示词组别与推理开关不一致')
    return ARMS[question['prompt_arm']]['prompt']


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError('nonstandard JSON constant')


def score_json_answer(raw_answer, question):
    result = dict(raw_answer=raw_answer, model_answer=None, normalized_answer=None,
                  is_correct=False, normalized_correct=False, format_valid=False,
                  scoring_error=None, intermediate_valid=None, scorer_version=VERSION)
    try:
        data = json.loads(raw_answer, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except (ValueError, TypeError):
        result['scoring_error'] = 'InvalidJSON'
        return result
    if not isinstance(data, dict) or not isinstance(data.get('final_answer'), str) or not data['final_answer'].strip():
        result['scoring_error'] = 'MissingOrInvalidFinalAnswer'
        return result
    answer = data['final_answer'].strip()
    result.update(model_answer=answer, normalized_answer=normalize_answer(answer),
                  is_correct=answer == question['answer'],
                  normalized_correct=normalize_answer(answer) == normalize_answer(question['answer']))
    structured = question['prompt_arm'] == 'off_structured_json'
    if not structured:
        result['format_valid'] = set(data) == {'final_answer'}
    else:
        people, relations, candidates = data.get('objects'), data.get('relations'), data.get('candidate_answers')
        people_valid = isinstance(people, list) and all(isinstance(p, str) and p for p in people)
        candidates_valid = isinstance(candidates, list) and all(isinstance(c, str) and c for c in candidates)
        relations_valid = isinstance(relations, list) and all(
            isinstance(edge, list) and len(edge) == 2 and all(isinstance(p, str) for p in edge)
            for edge in relations)
        shape_valid = (set(data) == {'order_basis', 'objects', 'relations', 'candidate_answers', 'final_answer'}
                       and isinstance(data.get('order_basis'), str) and bool(data.get('order_basis'))
                       and people_valid and candidates_valid and relations_valid)
        if shape_valid:
            shape_valid = (len(people) == len(set(people))
                           and len(candidates) == len(set(candidates))
                           and all(p in people for edge in relations for p in edge))
        result['format_valid'] = shape_valid
        if shape_valid:
            verification = question['verification']
            solved = verify_order(verification['people'], verification['constraints'],
                                  verification.get('target_position'), target_pair=verification.get('target_pair'))
            result['intermediate_valid'] = (
                data['order_basis'] == verification.get('relation_description', '从早到晚')
                and set(people) == set(verification['people'])
                and Counter(map(tuple, relations)) == Counter(map(tuple, verification['constraints']))
                and set(candidates) == set(solved['possible_answers'])
            )
        else:
            result['intermediate_valid'] = False
    if not result['format_valid']:
        result['scoring_error'] = 'SchemaMismatch'
    return result
