"""对齐原题和等价变体，区分回答一致性与正确性。"""
import argparse
import hashlib
import json
from pathlib import Path


def analyze(baseline, changed, variants):
    if baseline.get('run_type') != 'api' or changed.get('run_type') != 'api':
        raise ValueError('只比较真实API报告，不能混入模拟成绩')
    for field in ('model', 'prompt_version', 'prompt', 'request_config'):
        if baseline.get(field) != changed.get(field):
            raise ValueError(f'实验配置不一致：{field}')
    if any(v.get('parent_dataset_sha256') != baseline['dataset_sha256'] for v in variants):
        raise ValueError('变体不是从该原题版本生成')
    originals = {r['id']: r for r in baseline['results']}
    answers = {r['id']: r for r in changed['results']}
    if len(answers) != len(changed['results']):
        raise ValueError('变体报告含重复题目记录')
    if set(answers) - {v['id'] for v in variants}:
        raise ValueError('变体报告包含未知题目')
    groups = {}
    for variant in variants:
        groups.setdefault(variant['parent_id'], []).append(variant)
    rows = []
    successful_pairs = 0
    changed_pairs = 0
    for parent_id, members in groups.items():
        original = originals[parent_id]
        if any(v['answer'] != original['expected_answer'] for v in members):
            raise ValueError('原题与变体标准答案不一致')
        selected = [answers.get(v['id']) for v in members]
        complete = original['status'] == 'success' and all(
            r is not None and r['status'] == 'success' for r in selected)
        variants_output = []
        for variant, result in zip(members, selected):
            if result is not None and result['status'] == 'success' and original['status'] == 'success':
                successful_pairs += 1
                changed_pairs += result['model_answer'] != original['model_answer']
            variants_output.append({
                'id': variant['id'],
                'answer': result['model_answer'] if result else None,
                'status': result['status'] if result else 'pending',
                'is_correct': result['is_correct'] if result else None,
            })
        observed = [original['model_answer']] + [r['model_answer'] for r in selected if r and r['status'] == 'success']
        rows.append({
            'parent_id': parent_id, 'category': members[0]['category'],
            'expected_answer': original['expected_answer'],
            'baseline_answer': original['model_answer'], 'variants': variants_output,
            'complete': complete,
            'answers_changed': len(set(observed)) > 1 if complete else None,
            'all_correct': (original['is_correct'] is True and all(r['is_correct'] is True for r in selected)) if complete else None,
        })
    comparable = [r for r in rows if r['complete']]
    return {
        'baseline_run_id': baseline['run_id'], 'variant_run_id': changed['run_id'],
        'question_families': len(rows), 'comparable_families': len(comparable),
        'changed_families': sum(r['answers_changed'] is True for r in comparable),
        'consistent_families': sum(r['answers_changed'] is False for r in comparable),
        'all_correct_families': sum(r['all_correct'] is True for r in comparable),
        'successful_pairs': successful_pairs, 'changed_pairs': changed_pairs,
        'baseline_accuracy': baseline['accuracy'], 'variant_accuracy': changed['accuracy'],
        'cases': rows,
        'limitation': '每个版本只调用一次，未设置原题重复调用对照；回答差异不能单独归因于条件顺序。变体不作为独立的新任务样本。',
    }


def main():
    root = Path(__file__).parent
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline', type=Path, default=root / 'experiments/test_v2_20261128.json')
    parser.add_argument('--variant-report', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=root / 'reports/order_analysis.json')
    args = parser.parse_args()
    dataset_path = root / 'datasets/test_order_variants.json'
    raw = dataset_path.read_bytes()
    changed = json.loads(args.variant_report.read_text(encoding='utf-8'))
    if hashlib.sha256(raw).hexdigest() != changed['dataset_sha256']:
        raise ValueError('变体题库与报告哈希不一致')
    result = analyze(json.loads(args.baseline.read_text(encoding='utf-8')), changed,
                     json.loads(raw.decode('utf-8')))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('可比较题组：', result['comparable_families'])
    print('回答发生变化的题组：', result['changed_families'])
    print('回答一致的题组：', result['consistent_families'])
    print('原题与全部变体都正确的题组：', result['all_correct_families'])
    print('与原题回答不同的变体：', result['changed_pairs'], '/', result['successful_pairs'])
    for row in result['cases']:
        if row['answers_changed']:
            print(row['parent_id'], '标准答案：', row['expected_answer'],
                  '原题回答：', row['baseline_answer'],
                  '变体回答：', [v['answer'] for v in row['variants']])
    print(result['limitation'])


if __name__ == '__main__':
    main()
