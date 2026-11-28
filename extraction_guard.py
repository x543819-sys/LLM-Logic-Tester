"""固定题式的关系提取审计：不读取标准答案或verification，不猜测不支持的语句。"""
from collections import Counter
import json
import re
from prompting_protocol import unique_object, reject_constant
from replay_hybrid_solver import BASES
from verify_order import verify_order

VERSION = 'fixed-template-extraction-guard-v1'
POLICY = '仅依据全部给定条件作答；所问答案不能唯一确定时回答无法确定，全部条件不能同时成立时回答条件矛盾。'
DOMAINS = {
    '到达时间': ('arrival', '从早到晚', {'早到': 1, '晚到': -1}),
    '高度': ('height', '从高到低', {'高': 1, '矮': -1}),
    '重量': ('weight', '从重到轻', {'重': 1, '轻': -1}),
}


class UnsupportedInput(ValueError):
    pass


def parse_source(question_text):
    """严格解析声明、每条条件和查询。返回约束，不计算或读取正确答案。"""
    pattern = r'对象为([^，]+)，它们的(到达时间|高度|重量)互不相同。条件：([^。]+)。(.+？)' + re.escape(POLICY)
    match = re.fullmatch(pattern, question_text)
    if match is None:
        raise UnsupportedInput('UnsupportedQuestionFormat')
    names, attribute, condition_text, query_text = match.groups()
    people = names.split('、')
    if (not 1 <= len(people) <= 8 or len(set(people)) != len(people)
            or any(re.fullmatch(r'[\w\u3400-\u9fff]{1,32}', p) is None for p in people)):
        raise UnsupportedInput('InvalidSourceObjects')
    dimension, basis, comparisons = DOMAINS[attribute]
    edges, evidence = [], []
    for index, clause in enumerate(condition_text.split('；'), 1):
        # Check every named pair so ambiguous names cannot select a relation by regex order.
        matches = [(a, b, operator) for a in people for b in people for operator in comparisons
                   if clause == f'{a}比{b}{operator}']
        if len(matches) != 1:
            raise UnsupportedInput(f'UnsupportedCondition:{index}')
        a, b, operator = matches[0]
        edge = [a, b] if comparisons[operator] == 1 else [b, a]
        edges.append(edge)
        evidence.append(dict(condition_index=index, text=clause, normalized_relation=edge))
    position = re.fullmatch(r'按(从早到晚|从高到低|从重到轻)排列，排在第([1-8])位的对象是哪个？', query_text)
    pair_queries = [(a, b, comparison) for a in people for b in people
                    for comparison in ('更早到', '更高', '更重')
                    if query_text == f'仅比较{a}和{b}，哪个{comparison}？']
    if position:
        if position.group(1) != basis or int(position.group(2)) > len(people):
            raise UnsupportedInput('QueryDirectionOrRangeMismatch')
        query = dict(target_position=int(position.group(2)), target_pair=None)
    elif len(pair_queries) == 1:
        a, b, comparison = pair_queries[0]
        desired = {'更早到': 'arrival', '更高': 'height', '更重': 'weight'}[comparison]
        if desired != dimension or a == b:
            raise UnsupportedInput('InvalidPairQuery')
        query = dict(target_position=None, target_pair=[a, b])
    else:
        raise UnsupportedInput('UnsupportedQuery')
    return dict(objects=people, relations=edges, order_basis=basis, dimension=dimension,
                query=query, query_evidence=query_text, evidence=evidence, parsed_condition_count=len(edges))


def audit_extraction(raw_answer, question_text):
    result = dict(guard_version=VERSION, status='needs_review', issues=[], source=None, model=None,
                  missing_objects=[], extra_objects=[], missing_relations=[], extra_relations=[])
    try:
        source = parse_source(question_text)
        result['source'] = source
    except (UnsupportedInput, TypeError) as error:
        result['issues'].append(dict(code='UnsupportedSource', detail=str(error)))
        return result
    try:
        data = json.loads(raw_answer, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except (ValueError, TypeError):
        result['issues'].append(dict(code='InvalidModelJSON'))
        return result
    if not isinstance(data, dict):
        result['issues'].append(dict(code='InvalidModelObject'))
        return result
    people, edges, basis = data.get('objects'), data.get('relations'), data.get('order_basis')
    if (not isinstance(people, list) or not 1 <= len(people) <= 8
            or not all(isinstance(p, str) and p for p in people) or len(set(people)) != len(people)):
        result['issues'].append(dict(code='InvalidModelObjects'))
        return result
    if (not isinstance(edges, list) or not all(isinstance(edge, list) and len(edge) == 2
            and all(isinstance(p, str) and p in people for p in edge) for edge in edges)):
        result['issues'].append(dict(code='InvalidModelRelations'))
        return result
    produced = BASES.get(basis) if isinstance(basis, str) else None
    desired = BASES[source['order_basis']]
    if produced is None or produced[0] != desired[0]:
        result['issues'].append(dict(code='UnknownOrIncompatibleDirection'))
        return result
    flipped = produced[1] != desired[1]
    normalized = [[b,a] for a,b in edges] if flipped else edges
    result['model'] = dict(objects=people, relations=normalized, order_basis=source['order_basis'],
                           original_order_basis=basis, direction_flipped=flipped)
    result['missing_objects'] = sorted(set(source['objects']) - set(people))
    result['extra_objects'] = sorted(set(people) - set(source['objects']))
    if result['missing_objects'] or result['extra_objects']:
        result['issues'].append(dict(code='ObjectCoverageMismatch'))
    expected, actual = Counter(map(tuple, source['relations'])), Counter(map(tuple, normalized))
    result['missing_relations'] = [list(edge) for edge in sorted((expected-actual).elements())]
    result['extra_relations'] = [list(edge) for edge in sorted((actual-expected).elements())]
    if result['missing_relations'] or result['extra_relations']:
        result['issues'].append(dict(code='DirectRelationMismatch'))
    if not result['issues']:
        result['status'] = 'validated'
    return result


def guarded_solve(raw_answer, question_text):
    audit = audit_extraction(raw_answer, question_text)
    if audit['status'] != 'validated':
        return dict(status='needs_review', answer=None, audit=audit)
    model, query = audit['model'], audit['source']['query']
    solved = verify_order(model['objects'], model['relations'], query['target_position'],
                           target_pair=query['target_pair'])
    return dict(status='answered', answer=solved['answer'],
                possible_answers=solved['possible_answers'], valid_order_count=solved['valid_order_count'], audit=audit)
