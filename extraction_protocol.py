"""只提取协议：完整检查模型给出的关系、证据和查询，再执行确定性求解。"""
from collections import Counter
import json

from extraction_guard import audit_extraction
from prompting_protocol import unique_object, reject_constant
from verify_order import verify_order

VERSION = 'extraction-only-v1'
PROMPT = (
    '你是排序条件提取助手。只提取题目明确给出的信息，不计算顺序、候选答案或最终答案。'
    '只输出一个标准JSON对象，禁止Markdown、解释、final_answer和candidate_answers字段。'
    '顶层恰有order_basis、objects、relations、query四个字段。'
    'objects为题目声明的全部对象名称数组，保持原名，不遗漏或重复。'
    'order_basis：到达时间用从早到晚，高度用从高到低，重量用从重到轻。'
    'relations为题目每一条直接条件的数组，不添加传递关系，不因发现矛盾而删改条件。'
    '每条关系恰有condition_index、before、after、evidence四个字段：'
    'condition_index为条件原文中从1开始的序号；before、after是按order_basis排在前、后的对象；'
    'evidence逐字复制对应条件，去掉分隔条件的分号和句号，不改写。'
    '注意反向比较：若原文是乙比甲晚到，则从早到晚的关系为before甲、after乙，evidence仍复制乙比甲晚到。'
    'query恰有target_position、target_pair、evidence三个字段。'
    '询问第几位时target_position为对应整数、target_pair为null；'
    '询问指定两者中谁更早到、更高或更重时target_position为null、target_pair为按题面顺序排列的两个对象数组。'
    'query.evidence逐字复制查询句，包含末尾问号，不包含后续作答规则。'
    '输出形状示例（仅展示结构，不是当前题目的答案）：'
    '{"order_basis":"从早到晚","objects":["甲","乙"],'
    '"relations":[{"condition_index":1,"before":"甲","after":"乙","evidence":"乙比甲晚到"}],'
    '"query":{"target_position":1,"target_pair":null,"evidence":"按从早到晚排列，排在第1位的对象是哪个？"}}'
)


def _shape_valid(data):
    if not isinstance(data, dict) or set(data) != {'order_basis', 'objects', 'relations', 'query'}:
        return False
    people, relations, query = data['objects'], data['relations'], data['query']
    if (not isinstance(data['order_basis'], str) or not data['order_basis']
            or not isinstance(people, list) or not 1 <= len(people) <= 8
            or not all(isinstance(p, str) and p.strip() for p in people)
            or len(set(people)) != len(people) or not isinstance(relations, list)):
        return False
    for relation in relations:
        if (not isinstance(relation, dict)
                or set(relation) != {'condition_index', 'before', 'after', 'evidence'}
                or type(relation['condition_index']) is not int or relation['condition_index'] < 1
                or not all(isinstance(relation[k], str) and relation[k] in people for k in ('before', 'after'))
                or not isinstance(relation['evidence'], str) or not relation['evidence']):
            return False
    if (not isinstance(query, dict) or set(query) != {'target_position', 'target_pair', 'evidence'}
            or not isinstance(query['evidence'], str) or not query['evidence']):
        return False
    position, pair = query['target_position'], query['target_pair']
    if position is not None:
        return type(position) is int and 1 <= position <= len(people) and pair is None
    return (isinstance(pair, list) and len(pair) == 2
            and all(isinstance(p, str) and p in people for p in pair) and pair[0] != pair[1])


def extract_and_solve(raw_answer, question_text):
    """只接收模型原文和题面；标准答案/verification无法进入此接口。"""
    result = dict(protocol_version=VERSION, status='needs_review', answer=None, format_valid=False,
                  objects_valid=None, relations_valid=None, evidence_valid=None, query_valid=None,
                  issues=[], audit=None, extracted_query=None)
    try:
        data = json.loads(raw_answer, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except (ValueError, TypeError):
        result['issues'].append({'code': 'InvalidExtractionJSON'})
        return result
    if not _shape_valid(data):
        result['issues'].append({'code': 'InvalidExtractionSchema'})
        return result
    result['format_valid'] = True
    converted = dict(objects=data['objects'], order_basis=data['order_basis'],
                     relations=[[r['before'], r['after']] for r in data['relations']])
    audit = audit_extraction(json.dumps(converted, ensure_ascii=False), question_text)
    result['audit'] = audit
    result['issues'].extend(audit['issues'])
    source = audit['source']
    if source is None:
        return result
    result['objects_valid'] = set(data['objects']) == set(source['objects'])
    if audit['model'] is not None:
        normalized = audit['model']['relations']
        result['relations_valid'] = Counter(map(tuple, normalized)) == Counter(map(tuple, source['relations']))
        # Every original condition must have exactly one correctly indexed quote AND its matching relation.
        observed = Counter((r['condition_index'], r['evidence'], tuple(edge))
                           for r, edge in zip(data['relations'], normalized))
        expected = Counter((r['condition_index'], r['text'], tuple(r['normalized_relation']))
                           for r in source['evidence'])
        result['evidence_valid'] = (observed == expected and data['query']['evidence'] == source['query_evidence'])
        if not result['evidence_valid']:
            result['issues'].append({'code': 'EvidenceMismatch'})
    query = {k: data['query'][k] for k in ('target_position', 'target_pair')}
    result['extracted_query'] = query
    result['query_valid'] = query == source['query']
    if not result['query_valid']:
        result['issues'].append({'code': 'QueryMismatch'})
    if result['issues']:
        return result
    # Use the CHECKED MODEL query and relations, never substitute parsed source or label constraints.
    solved = verify_order(audit['model']['objects'], audit['model']['relations'],
                          query['target_position'], target_pair=query['target_pair'])
    result.update(status='answered', answer=solved['answer'],
                  valid_order_count=solved['valid_order_count'], possible_answers=solved['possible_answers'])
    return result


def score_extraction(raw_answer, question):
    computed = extract_and_solve(raw_answer, question['question'])
    # Expected answer is consulted only AFTER extraction checking and solving have finished.
    return dict(raw_answer=raw_answer, model_answer=computed['answer'],
                is_correct=computed['status'] == 'answered' and computed['answer'] == question['answer'],
                format_valid=computed['format_valid'], extraction=computed, scorer_version=VERSION)


def summarize_extraction(report):
    records = report['results']
    succeeded = [r for r in records if r['status'] == 'success']
    answered = [r for r in succeeded if r['extraction']['status'] == 'answered']
    total = report['total']
    correct = sum(r['is_correct'] is True for r in answered)
    checks = {}
    for field in ('format_valid', 'objects_valid', 'relations_valid', 'evidence_valid', 'query_valid'):
        values = [r['extraction'][field] for r in succeeded]
        passed = sum(value is True for value in values)
        checks[field] = dict(passed=passed, checked=sum(value is not None for value in values),
                             successful_requests=len(succeeded),
                             pass_over_success=passed / len(succeeded) if succeeded else None)
    return dict(protocol_version=VERSION, run_id=report['run_id'], run_type=report['run_type'],
                total=total, request_success=len(succeeded),
                request_failed=sum(r['status'] == 'failed' for r in records), pending=total-len(records),
                answered=len(answered), needs_review=len(succeeded)-len(answered), correct=correct,
                wrong_answered=len(answered)-correct, coverage=len(answered)/total if total else None,
                correct_over_all=correct/total if total else None,
                accuracy_on_answered=correct/len(answered) if answered else None, checks=checks)
