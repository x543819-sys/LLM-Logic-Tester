import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from eval_runner import summarize


def analyze(report, trials):
    if report.get('run_type') != 'api' or report.get('dataset_split') != 'thinking':
        raise ValueError('需要thinking题集的真实API报告')
    if report['request_config']['thinking'] != 'per-trial':
        raise ValueError('报告未按每条计划切换模式')
    schedule = {q['id']: q for q in trials}
    if len(schedule) != 54 or Counter(q['thinking_mode'] for q in trials) != {'enabled': 27, 'disabled': 27}:
        raise ValueError('模式对照计划必须各27次且编号唯一')
    result_map = {r['id']: r for r in report['results']}
    if len(result_map) != len(report['results']) or set(result_map) - set(schedule):
        raise ValueError('结果含重复或未知请求')
    for record in report['results']:
        trial = schedule[record['id']]
        for field in ('question', 'thinking_mode', 'paired_trial_id'):
            if record.get(field) != trial[field]:
                raise ValueError('返回记录与模式计划不匹配')
        if record['expected_answer'] != trial['answer']:
            raise ValueError('标准答案不一致')
    modes = {}
    for mode in ('disabled', 'enabled'):
        mode_trials = [q for q in trials if q['thinking_mode'] == mode]
        records = [r for r in report['results'] if r['thinking_mode'] == mode]
        summary = summarize(mode_trials, records)
        cells = defaultdict(list)
        for record in records:
            if record['status'] == 'success':
                cells[(record['parent_id'], record['condition_version'])].append(record['model_answer'])
        summary['complete_cells'] = sum(len(values) == 3 for values in cells.values())
        summary['variable_complete_cells'] = sum(len(values) == 3 and len(set(values)) > 1 for values in cells.values())
        summary['truncated_count'] = sum(r.get('error_type') == 'TruncatedAnswer' for r in records)
        summary['reasoning_observed_requests'] = sum(r.get('reasoning_observed') is True for r in records)
        summary['system_fingerprints'] = sorted({r['system_fingerprint'] for r in records if r.get('system_fingerprint')})
        summary['family_accuracy'] = {
            parent: {'correct': sum(r['is_correct'] is True for r in records if r['parent_id'] == parent), 'total': 9}
            for parent in sorted({q['parent_id'] for q in mode_trials})
        }
        modes[mode] = summary
    pairs = defaultdict(dict)
    for trial in trials:
        pairs[trial['paired_trial_id']][trial['thinking_mode']] = result_map.get(trial['id'])
    outcomes = Counter()
    for pair in pairs.values():
        off, on = pair['disabled'], pair['enabled']
        if not off or not on or off['status'] != 'success' or on['status'] != 'success':
            outcomes['unavailable'] += 1
        else:
            outcomes[f"off_{'correct' if off['is_correct'] else 'wrong'}_on_{'correct' if on['is_correct'] else 'wrong'}"] += 1
    return {
        'run_id': report['run_id'], 'request_config': report['request_config'],
        'modes': modes, 'paired_outcomes': dict(outcomes),
        'limitation': '3道事后选择的困难题，每版本每模式3次。两组请求随机交错，但不共享模型采样种子；本次更大的统一输出额度与历史256额度不同。仅作该配置下的描述性比较，不推断总体能力或因果显著性。',
    }


def format_analysis(result):
    lines = ['推理模式单变量对比（两组统一输出额度）', str(result['request_config'])]
    for mode, summary in result['modes'].items():
        lines += [f'\n{mode}',
                  f"正确{summary['correct_count']}/{summary['total']}，严格准确率{summary['accuracy']:.2%}",
                  f"成功{summary['success_count']}，失败{summary['failed_count']}，未处理{summary['pending_count']}，截断{summary['truncated_count']}",
                  f"完整题面单元{summary['complete_cells']}/9，其中回答变化{summary['variable_complete_cells']}",
                  f"分题结果：{summary['family_accuracy']}",
                  f"遥测：{summary['telemetry']}",
                  f"观察到推理内容的请求数：{summary['reasoning_observed_requests']}",
                  f"服务端指纹：{summary['system_fingerprints']}"]
    lines += ['\n匹配结果：' + str(result['paired_outcomes']), result['limitation']]
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('report', type=Path)
    parser.add_argument('--dataset', type=Path, default=Path(__file__).parent / 'datasets/thinking_control.json')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    raw = args.dataset.read_bytes()
    report = json.loads(args.report.read_text(encoding='utf-8'))
    if report['dataset_sha256'] != hashlib.sha256(raw).hexdigest():
        raise ValueError('计划文件哈希不匹配')
    result = analyze(report, json.loads(raw.decode('utf-8')))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(format_analysis(result))
