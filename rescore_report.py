"""用公开评分规则离线补充旧报告，拒绝覆盖原始证据文件。"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
from eval_runner import summarize
from scoring import score_answer


def rescore(report, questions):
    result = copy.deepcopy(report)
    by_id = {q['id']: q for q in questions}
    for record in result['results']:
        question = by_id[record['id']]
        if (record['question'], record['expected_answer']) != (question['question'], question['answer']):
            raise ValueError('题目或标准答案已改变，不能离线补算')
        if record.get('status', 'success') != 'success':
            continue
        raw_available = isinstance(record.get('raw_answer'), str)
        scores = score_answer(record['raw_answer'] if raw_available else record['model_answer'], question)
        if scores['is_correct'] != record['is_correct']:
            raise ValueError('严格评分与历史结果不同，停止补算')
        if not raw_available:
            scores.pop('raw_answer')
        record.update(scores)
        record['status'] = 'success'
        record['scoring_input'] = 'raw_answer' if raw_available else 'stored_model_answer'
    result.update(summarize(questions, result['results']))
    result['report_variant'] = 'offline_rescored'
    result['posthoc_note'] = '未发起新模型请求。缺少原始回答时使用历史保存的model_answer，无法恢复已被裁剪的空白；不补造耗时和Token。'
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('report', type=Path)
    parser.add_argument('--dataset', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if args.report.resolve() == args.output.resolve():
        raise ValueError('输出不能覆盖原始报告')
    raw_dataset = args.dataset.read_bytes()
    report = json.loads(args.report.read_text(encoding='utf-8-sig'))
    if report.get('dataset_sha256') != hashlib.sha256(raw_dataset).hexdigest():
        raise ValueError('题库文件与历史报告哈希不一致')
    derived = rescore(report, json.loads(raw_dataset.decode('utf-8-sig')))
    derived['source_report_sha256'] = hashlib.sha256(args.report.read_bytes()).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(derived, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('离线补算完成；原始报告未修改：', args.output)
