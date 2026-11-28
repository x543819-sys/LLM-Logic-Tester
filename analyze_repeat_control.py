"""比较同题面重复回答与跨顺序回答；只作小样本描述，不做显著性结论。"""
import argparse
from collections import Counter, defaultdict
import hashlib
from itertools import combinations, product
import json
from pathlib import Path


def disagreement(pairs):
    pairs = list(pairs)
    different = sum(a['model_answer'] != b['model_answer'] for a, b in pairs)
    return dict(different=different, pairs=len(pairs),
                rate=different / len(pairs) if pairs else None)


def analyze(report, trials):
    if report.get('run_type') != 'api' or report.get('dataset_split') != 'repeat':
        raise ValueError('需要repeat题集的真实API报告')
    schedule = {q['id']: q for q in trials}
    if len(schedule) != len(trials):
        raise ValueError('请求计划编号重复')
    by_id = {r['id']: r for r in report['results']}
    if len(by_id) != len(report['results']) or set(by_id) - set(schedule):
        raise ValueError('报告存在重复或未知请求')
    cells = defaultdict(list)
    for trial in trials:
        record = by_id.get(trial['id'])
        if record is None:
            continue
        if (record['question'], record['expected_answer']) != (trial['question'], trial['answer']):
            raise ValueError('报告题目或答案与计划不一致')
        cells[(trial['parent_id'], trial['condition_version'])].append(record)

    summaries = []
    within_all, between_all = [], []
    for parent_id in sorted({q['parent_id'] for q in trials}):
        family_cells, success_by_version = [], {}
        for version in ('original', 'order_1', 'order_2'):
            records = cells[(parent_id, version)]
            success = [r for r in records if r['status'] == 'success']
            success_by_version[version] = success
            counts = Counter(r['model_answer'] for r in success)
            family_cells.append({
                'version': version,
                'expected_answer': next(q['answer'] for q in trials if q['parent_id'] == parent_id),
                'answers': dict(counts), 'success_count': len(success),
                'failed_count': sum(r['status'] == 'failed' for r in records),
                'pending_count': 3 - len(records),
                'correct_count': sum(r['is_correct'] is True for r in success),
                'varies_within_same_text': len(counts) > 1,
                'served_models': sorted({r['served_model'] for r in success if r.get('served_model')}),
            })
        within = [pair for success in success_by_version.values() for pair in combinations(success, 2)]
        between = [pair for a, b in combinations(success_by_version.values(), 2) for pair in product(a, b)]
        within_all.extend(within)
        between_all.extend(between)
        summaries.append({'parent_id': parent_id, 'cells': family_cells,
                          'within_text_disagreement': disagreement(within),
                          'between_order_disagreement': disagreement(between)})
    return {
        'run_id': report['run_id'], 'request_count': report['total'],
        'success_count': report['success_count'], 'failed_count': report['failed_count'],
        'pending_count': report['pending_count'],
        'accuracy': report['accuracy'], 'telemetry': report.get('telemetry'),
        'variable_cells': sum(c['varies_within_same_text'] for f in summaries for c in f['cells']),
        'total_cells': len(summaries) * 3,
        'within_text_disagreement': disagreement(within_all),
        'between_order_disagreement': disagreement(between_all),
        'families': summaries,
        'limitation': '3题按此前不稳定结果挑选，每单元仅3次。配对统计非独立，仅描述，不能确证因果或推广到整个题集。未设置temperature，沿用服务端默认。',
    }


def format_analysis(result):
    lines = ['27次重复对照实验', f"成功{result['success_count']}，失败{result['failed_count']}，未处理{result['pending_count']}",
             f"严格准确率：{result['accuracy']:.2%}",
             f"同一题面内出现不同回答的单元：{result['variable_cells']}/{result['total_cells']}"]
    for family in result['families']:
        lines.append('\n' + family['parent_id'])
        for cell in family['cells']:
            lines.append(f"{cell['version']}：{cell['answers']}；正确{cell['correct_count']}/3；失败{cell['failed_count']}；未处理{cell['pending_count']}")
        for field, label in [('within_text_disagreement', '同题面回答不一致比例'), ('between_order_disagreement', '跨顺序回答不一致比例')]:
            metric = family[field]
            rate = '不适用' if metric['rate'] is None else f"{metric['rate']:.2%}"
            lines.append(f"{label}：{metric['different']}/{metric['pairs']}（{rate}）")
    lines += ['\n总体配对统计（配对不独立）']
    for field in ('within_text_disagreement', 'between_order_disagreement'):
        lines.append(f"{field}: {result[field]}")
    lines.append(result['limitation'])
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('report', type=Path)
    parser.add_argument('--dataset', type=Path, default=Path(__file__).parent / 'datasets/repeat_control.json')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    raw = args.dataset.read_bytes()
    report = json.loads(args.report.read_text(encoding='utf-8'))
    if report['dataset_sha256'] != hashlib.sha256(raw).hexdigest():
        raise ValueError('请求计划哈希与报告不一致')
    result = analyze(report, json.loads(raw.decode('utf-8')))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(format_analysis(result))
