import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from eval_runner import summarize
from prompting_protocol import ARMS, VERSION


def analyze(report, trials):
    if report.get('run_type') != 'api' or report.get('scoring_protocol') != VERSION:
        raise ValueError('需要该JSON最终字段协议的真实报告')
    if report.get('prompt_templates') != ARMS:
        raise ValueError('提示词模板与已固定的协议不同')
    if report.get('request_config', {}).get('max_tokens') != 4096 or report.get('request_config', {}).get('thinking') != 'per-trial':
        raise ValueError('调用额度或模式配置不符合固定协议')
    schedule = {q['id']: q for q in trials}
    if len(schedule) != 81 or Counter(q['prompt_arm'] for q in trials) != {arm: 27 for arm in ARMS}:
        raise ValueError('需三组各27次的固定计划')
    records = {r['id']: r for r in report['results']}
    if len(records) != len(report['results']) or set(records) - set(schedule):
        raise ValueError('结果含重复或未知编号')
    for record in report['results']:
        trial = schedule[record['id']]
        for field in ('question', 'prompt_arm', 'thinking_mode'):
            if record.get(field) != trial[field]:
                raise ValueError('报告与请求计划不一致')
        if record['expected_answer'] != trial['answer']:
            raise ValueError('标准答案不一致')
    summaries = {}
    for arm in ARMS:
        questions = [q for q in trials if q['prompt_arm'] == arm]
        selected = [r for r in report['results'] if r['prompt_arm'] == arm]
        summary = summarize(questions, selected)
        summary['invalid_json_count'] = sum(r.get('scoring_error') == 'InvalidJSON' for r in selected)
        summary['intermediate_checked_count'] = sum(r.get('intermediate_valid') is not None for r in selected)
        summary['intermediate_valid_count'] = sum(r.get('intermediate_valid') is True for r in selected)
        summary['truncated_count'] = sum(r.get('error_type') == 'TruncatedAnswer' for r in selected)
        summary['reasoning_observed_requests'] = sum(r.get('reasoning_observed') is True for r in selected)
        summary['family_accuracy'] = {
            parent: {'correct': sum(r['is_correct'] is True for r in selected if r['parent_id'] == parent), 'total': 9}
            for parent in sorted({q['parent_id'] for q in questions})
        }
        cells = defaultdict(list)
        for record in selected:
            if record['status'] == 'success' and isinstance(record.get('model_answer'), str):
                cells[(record['parent_id'], record['condition_version'])].append(record.get('model_answer'))
        summary['complete_cells'] = sum(len(values) == 3 for values in cells.values())
        summary['variable_cells'] = sum(len(values) == 3 and len(set(values)) > 1 for values in cells.values())
        summaries[arm] = summary
    matched = {}
    for trial in trials:
        matched.setdefault(trial['paired_trial_id'], {})[trial['prompt_arm']] = records.get(trial['id'])
    complete = [pair for pair in matched.values() if all(
        pair.get(arm) is not None and pair[arm]['status'] == 'success' for arm in ARMS)]
    matched_scores = {}
    for arm in ARMS:
        correct = sum(pair[arm]['is_correct'] is True for pair in complete)
        matched_scores[arm] = {'correct': correct, 'total': len(complete),
                              'accuracy': correct / len(complete) if complete else None}
    return {
        'run_id': report['run_id'], 'request_config': report['request_config'],
        'scoring_protocol': VERSION, 'arms': summaries,
        'complete_matched_cases': len(complete), 'matched_scores': matched_scores,
        'limitation': '3道事后选出的困难题，各3种顺序、3次重复。三组统一使用最终字段评分；不是此前纯文本整段严格匹配的直接复现。中间结构仅作辅助核验，不覆盖最终答案评分。单次小样本探索不能推广为模型整体能力。',
    }


def format_analysis(result):
    lines = ['提示词与原生推理三组对照', str(result['request_config'])]
    for arm, stats in result['arms'].items():
        lines += [f'\n{arm}', f"final_answer严格正确{stats['correct_count']}/{stats['total']}（{stats['accuracy']:.2%}）",
                  f"请求成功{stats['success_count']}，失败{stats['failed_count']}，未处理{stats['pending_count']}，截断{stats['truncated_count']}",
                  f"格式合规{stats['format_valid_count']}/{stats['format_checked_count']}；无效JSON {stats['invalid_json_count']}",
                  f"结构核验通过{stats['intermediate_valid_count']}/{stats['intermediate_checked_count']}",
                  f"固定题面完整单元{stats['complete_cells']}，其中最终答案变化{stats['variable_cells']}",
                  f"分题成绩：{stats['family_accuracy']}", f"遥测：{stats['telemetry']}"]
    lines.append('\n三组请求均成功的匹配样本：' + str(result['complete_matched_cases']))
    lines.append(str(result['matched_scores']))
    lines.append(result['limitation'])
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('report', type=Path)
    parser.add_argument('--dataset', type=Path, default=Path(__file__).parent / 'datasets/prompting_control.json')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    raw = args.dataset.read_bytes()
    report = json.loads(args.report.read_text(encoding='utf-8'))
    if report['dataset_sha256'] != hashlib.sha256(raw).hexdigest():
        raise ValueError('请求计划哈希不一致')
    result = analyze(report, json.loads(raw.decode('utf-8')))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(format_analysis(result))
