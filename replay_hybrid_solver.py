"""离线回放：模型提取的关系 + 固定题面查询解析 + Python枚举。

求解函数只接收原始模型JSON和题面，不接收标准答案或verification。
仅支持本项目合成题的固定查询语法，不是通用自然语言解析器。
"""
import argparse
import json
from pathlib import Path
import re
from verify_order import verify_order

BASES = {
    '从早到晚': ('arrival', 1), '从晚到早': ('arrival', -1),
    '从高到低': ('height', 1), '从高到矮': ('height', 1),
    '从低到高': ('height', -1), '从矮到高': ('height', -1),
    '从重到轻': ('weight', 1), '从轻到重': ('weight', -1),
}


def solve_from_model_output(raw_answer, question_text):
    if '互不相同' not in question_text:
        raise ValueError('仅支持声明无并列的固定题面')
    data = json.loads(raw_answer)
    people, edges = data['objects'], data['relations']
    if not isinstance(people, list) or not all(isinstance(p, str) and p for p in people):
        raise ValueError('模型对象列表无效')
    if not isinstance(edges, list) or not all(isinstance(edge, list) and len(edge) == 2 for edge in edges):
        raise ValueError('模型关系列表无效')
    position_match = re.search(r'按(从早到晚|从高到低|从重到轻)排列，排在第([1-8])位的对象是哪个？', question_text)
    pair_match = re.search(r'仅比较(.+?)和(.+?)，哪个(更早到|更高|更重)？', question_text)
    if position_match:
        basis = position_match.group(1)
        target_position = int(position_match.group(2))
        target_pair = None
    elif pair_match:
        basis = {'更早到': '从早到晚', '更高': '从高到低', '更重': '从重到轻'}[pair_match.group(3)]
        target_position = None
        target_pair = [pair_match.group(1), pair_match.group(2)]
    else:
        raise ValueError('题目查询不属于支持的固定语法')
    produced = BASES.get(data['order_basis'])
    wanted = BASES[basis]
    if produced is None or produced[0] != wanted[0]:
        raise ValueError('模型排序方向不能转换到查询方向')
    normalized = edges if produced[1] == wanted[1] else [[b,a] for a,b in edges]
    solved = verify_order(people, normalized, target_position, target_pair=target_pair)
    return dict(answer=solved['answer'], valid_order_count=solved['valid_order_count'],
                possible_answers=solved['possible_answers'],
                normalized_basis=basis, direction_flipped=produced[1] != wanted[1])


def replay(report):
    cases = []
    for record in report['results']:
        if record.get('prompt_arm') != 'off_structured_json':
            continue
        result = dict(id=record['parent_id'], model_answer=record.get('model_answer'),
                      original_correct=record['is_correct'], hybrid_answer=None,
                      hybrid_correct=False, error_type=None)
        try:
            if record['status'] != 'success':
                raise ValueError('原始请求未成功')
            solved = solve_from_model_output(record['raw_answer'], record['question'])
            result.update(solved)
            result['hybrid_answer'] = solved['answer']
            # 标准答案仅在求解完毕后用于评测，不传入求解函数。
            result['hybrid_correct'] = solved['answer'] == record['expected_answer']
        except (ValueError, TypeError, KeyError) as error:
            result['error_type'] = type(error).__name__
        cases.append(result)
    return dict(source_run_id=report['run_id'], run_type='offline_replay', total=len(cases),
                original_correct=sum(r['original_correct'] is True for r in cases),
                hybrid_correct=sum(r['hybrid_correct'] for r in cases),
                abstained=sum(r['error_type'] is not None for r in cases), cases=cases,
                limitation='复用原模型结构化输出的离线回放；查询解析只支持合成题固定语法，未发起新调用，不是通用自然语言端到端成绩。错误关系仍可导致错误答案。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('report', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = replay(json.loads(args.report.read_text(encoding='utf-8')))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('原模型最终答案正确：', result['original_correct'], '/', result['total'])
    print('模型关系加程序求解正确：', result['hybrid_correct'], '/', result['total'])
    print('无法处理：', result['abstained'])
    for case in result['cases']:
        print(case['id'], '原答案：', case['model_answer'], '回放答案：', case['hybrid_answer'], '正确：', case['hybrid_correct'])
    print(result['limitation'])
