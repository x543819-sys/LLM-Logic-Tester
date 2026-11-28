"""逐题保存、请求失败隔离和统计；不依赖模型SDK，便于离线验证。"""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from evaluation_types import ModelReply, RequestFailure
from scoring import score_answer


def summarize(questions, results):
    def counts(selected, total):
        succeeded = sum(r['status'] == 'success' for r in selected)
        failed = sum(r['status'] == 'failed' for r in selected)
        correct = sum(r['is_correct'] is True for r in selected)
        normalized_checked = sum('normalized_correct' in r for r in selected if r['status'] == 'success')
        normalized_correct = sum(r.get('normalized_correct') is True for r in selected)
        format_checked = sum('format_valid' in r for r in selected if r['status'] == 'success')
        format_valid = sum(r.get('format_valid') is True for r in selected)
        return {
            'total': total,
            'success_count': succeeded,
            'failed_count': failed,
            'pending_count': total - len(selected),
            'correct_count': correct,
            # 全题集口径：请求失败或尚未完成的题不会从分母中消失。
            'accuracy': correct / total if total else None,
            'successful_accuracy': correct / succeeded if succeeded else None,
            'normalized_checked_count': normalized_checked,
            'normalized_correct_count': normalized_correct,
            'normalized_accuracy': normalized_correct / total if total and succeeded and normalized_checked == succeeded else None,
            'format_checked_count': format_checked,
            'format_valid_count': format_valid,
            'format_valid_rate': format_valid / format_checked if format_checked else None,
        }

    summary = counts(results, len(questions))
    categories = {}
    for question in questions:
        category = question['category']
        categories[category] = categories.get(category, 0) + 1
    summary['category_stats'] = {
        category: counts([r for r in results if r['category'] == category], total)
        for category, total in categories.items()
    }
    latency = [r['latency_ms'] for r in results if type(r.get('latency_ms')) in (int, float)]
    summary['telemetry'] = {
        'timed_requests': len(latency),
        'mean_latency_ms': sum(latency) / len(latency) if latency else None,
        'served_models': sorted({r['served_model'] for r in results if r.get('served_model')}),
        'usage_observed_requests': sum(bool(r.get('usage')) for r in results),
    }
    for field in ('prompt_tokens', 'completion_tokens', 'total_tokens', 'reasoning_tokens'):
        values = [(r.get('usage') or {}).get(field) for r in results]
        values = [value for value in values if type(value) is int and value >= 0]
        summary['telemetry'][field] = sum(values) if values else None
        summary['telemetry'][field + '_observed_requests'] = len(values)
    return summary


def run_evaluation(questions, answer_fn, report_dir, metadata, resume_from=None, scorer=score_answer):
    if not questions:
        raise ValueError('题库不能为空')
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '_' + uuid4().hex[:8]
    progress_path = report_dir / f'progress_{run_id}.jsonl'
    report_path = report_dir / f'results_{run_id}.json'
    results = []
    report = dict(metadata)
    report.update(run_id=run_id, progress_file=progress_path.name)
    if resume_from is not None:
        report_path = Path(resume_from).resolve()
        if report_path.parent != report_dir.resolve():
            raise ValueError('续跑报告必须位于指定报告目录')
        previous = json.loads(report_path.read_text(encoding='utf-8'))
        for key in ('run_type', 'model', 'prompt', 'prompt_version', 'dataset_split',
                    'dataset_sha256', 'request_config', 'scoring_protocol', 'prompt_templates'):
            if previous.get(key) != metadata.get(key):
                raise ValueError(f'续跑配置与原实验不一致：{key}')
        name = previous['progress_file']
        if Path(name).name != name:
            raise ValueError('逐题记录文件名无效')
        progress_path = report_path.parent / name
        results = [json.loads(line) for line in progress_path.read_text(encoding='utf-8').splitlines()]
        if len(results) > len(questions):
            raise ValueError('逐题记录超出题库范围')
        for question, record in zip(questions, results):
            if any(record.get(field) != question[field] for field in ('id', 'question', 'category')):
                raise ValueError('逐题记录不是当前题库的连续前缀')
            if record.get('expected_answer') != question['answer']:
                raise ValueError('续跑标准答案不一致')
            if record.get('status') not in ('success', 'failed'):
                raise ValueError('续跑记录状态无效')
            if record['status'] == 'success' and record.get('is_correct') is not (record.get('model_answer') == question['answer']):
                raise ValueError('续跑记录评分不一致')
        report = dict(previous)
        print('已恢复逐题记录：', len(results), '；剩余题数：', len(questions) - len(results))
        # 历史记录可以按同一公开规则补算辅助指标，严格成绩不变。
        for question, record in zip(questions, results):
            if record['status'] == 'success' and 'normalized_correct' not in record:
                record.update(scorer(record.get('raw_answer') or record['model_answer'], question))

    def save_report():
        nonlocal report_path
        report.update(summarize(questions, results))
        report['results'] = results
        report['completed'] = len(results) == len(questions)
        temporary_path = report_path.with_suffix('.json.tmp')
        with temporary_path.open('w', encoding='utf-8') as file:
            json.dump(report, file, ensure_ascii=False, indent=2)
            file.flush()
            os.fsync(file.fileno())
        replaced = False
        for attempt in range(6):
            try:
                temporary_path.replace(report_path)
                replaced = True
                break
            except PermissionError:
                if attempt == 5:
                    break
                # 只重试本地文件替换，不会重发任何模型请求。
                time.sleep(0.05 * (2 ** attempt))
        if not replaced:
            # Windows有时持续占用旧文件。保留旧快照，写一个全新的可恢复快照。
            report['snapshot_recovery_count'] = report.get('snapshot_recovery_count', 0) + 1
            fallback = report_dir / f"results_{report['run_id']}_recovered_{uuid4().hex[:8]}.json"
            with fallback.open('x', encoding='utf-8') as file:
                json.dump(report, file, ensure_ascii=False, indent=2)
                file.flush()
                os.fsync(file.fileno())
            report_path = fallback
            print('旧汇总文件暂时不可替换，已另存新快照：', report_path)

    save_report()
    for question in questions[len(results):]:
        print('正在处理：', question['id'])
        record = {
            'id': question['id'],
            'category': question['category'],
            'question': question['question'],
            'expected_answer': question['answer'],
            'model_answer': None,
            'is_correct': None,
            'status': 'failed',
            'error_type': None,
            'request_started_at': datetime.now(timezone.utc).isoformat(),
        }
        for field in ('parent_id', 'condition_version', 'repeat_index', 'source_id',
                      'thinking_mode', 'paired_trial_id', 'prompt_arm'):
            if field in question:
                record[field] = question[field]
        fatal = False
        started = time.perf_counter()
        try:
            answer = answer_fn(question)
            if isinstance(answer, ModelReply):
                record['served_model'] = answer.served_model
                record['usage'] = answer.usage
                record['finish_reason'] = answer.finish_reason
                record['system_fingerprint'] = answer.system_fingerprint
                record['reasoning_observed'] = answer.reasoning_observed
                answer = answer.content
            if not isinstance(answer, str) or not answer.strip():
                raise RequestFailure('EmptyOrInvalidAnswer')
            record.update(scorer(answer, question))
            record['status'] = 'success'
        except RequestFailure as error:
            # 不保存服务端原始错误正文，以免写入请求头或其他敏感信息。
            record['error_type'] = error.error_type
            fatal = error.fatal
            if isinstance(error.reply, ModelReply):
                record.update(usage=error.reply.usage, served_model=error.reply.served_model,
                              finish_reason=error.reply.finish_reason,
                              system_fingerprint=error.reply.system_fingerprint,
                              reasoning_observed=error.reply.reasoning_observed,
                              partial_answer=error.reply.content)

        record['latency_ms'] = round((time.perf_counter() - started) * 1000, 3)

        # 文件保存错误不会被误认为模型请求错误；应立即抛出。
        with progress_path.open('a', encoding='utf-8') as file:
            file.write(json.dumps(record, ensure_ascii=False) + '\n')
            file.flush()
            os.fsync(file.fileno())
        results.append(record)
        save_report()
        print(question['id'], '已保存：', record['status'],
              '答案：', record['model_answer'], '错误：', record['error_type'])
        if fatal:
            print('鉴权或权限错误，停止后续请求；已完成记录已保存。')
            break

    return report, report_path
