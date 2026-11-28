"""独立的只提取流程；默认运行固定模拟案例，不改变 main.py 的历史实验。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

from check_dataset import check_dataset
from eval_runner import run_evaluation
from evaluation_types import RequestFailure
from extraction_guard import VERSION as GUARD_VERSION, parse_source
from extraction_protocol import VERSION, PROMPT, score_extraction, summarize_extraction
from model_client import make_answerer
from render_extraction_report import render_extraction_report

ROOT = Path(__file__).parent


def main(argv=None):
    parser = argparse.ArgumentParser(description='只提取条件 → 原文/关系/查询检查 → Python求解')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--demo', action='store_true', help='固定模拟输出，故意包含错误与请求失败（默认）')
    mode.add_argument('--api', action='store_true', help='真实请求，会消耗API额度')
    parser.add_argument('--check-only', action='store_true', help='只检查输入题库和题式，不调用模型')
    parser.add_argument('--dataset', type=Path, help='真实请求/题库检查使用的JSON题库；默认既有12道开发题')
    parser.add_argument('--report-dir', type=Path, default=ROOT / 'reports')
    parser.add_argument('--resume-report', type=Path)
    parser.add_argument('--html-report', action='store_true')
    parser.add_argument('--thinking', choices=('disabled', 'enabled'), default='disabled')
    parser.add_argument('--max-tokens', type=int, default=4096)
    args = parser.parse_args(argv)
    demo = not args.api and not args.check_only
    if demo and args.dataset is not None:
        parser.error('模拟演示使用固定fixture；自定义题库请使用--check-only或--api')
    data_path = ROOT / 'datasets/extraction_demo.json' if demo else (args.dataset or ROOT / 'datasets/fresh_questions.json')
    raw_data = data_path.read_bytes()
    questions = json.loads(raw_data.decode('utf-8-sig'))
    check = check_dataset(questions, require_verification=True)
    for item in questions:
        parse_source(item['question'])
    if args.check_only:
        print(f'只提取流程的题库及受限题式检查通过：{len(questions)}题；未调用模型。')
        return 0
    if demo:
        print('固定模拟演示：含人为构造的提取错误及请求失败，不代表模型能力。')
        def answer_fn(question):
            if question.get('demo_error'):
                raise RequestFailure(question['demo_error'])
            return json.dumps(question['demo_response'], ensure_ascii=False)
    else:
        if any('demo_response' in q or 'demo_error' in q for q in questions):
            raise ValueError('真实评测不能使用模拟fixture题库')
        api_key = os.environ.get('DEEPSEEK_API_KEY')
        if not api_key:
            raise ValueError('请先设置 DEEPSEEK_API_KEY')
        answer_fn = make_answerer(api_key, PROMPT, thinking=args.thinking, max_tokens=args.max_tokens)
    metadata = dict(run_type='mock' if demo else 'api', model='mock' if demo else 'deepseek-flash',
                    prompt_version=VERSION, prompt=PROMPT, scoring_protocol=VERSION,
                    prompt_templates={'extraction': PROMPT, 'guard_version': GUARD_VERSION},
                    dataset_split='extraction_demo' if demo else 'extraction_dev',
                    dataset_file=data_path.name, dataset_sha256=hashlib.sha256(raw_data).hexdigest(),
                    dataset_check=check, request_config=None if demo else {
                        'max_tokens': args.max_tokens, 'thinking': args.thinking, 'timeout': 60, 'max_retries': 0})
    report, path = run_evaluation(questions, answer_fn, args.report_dir, metadata,
                                  resume_from=args.resume_report, scorer=score_extraction)
    summary = summarize_extraction(report)
    summary_path = path.parent / f"extraction_summary_{report['run_id']}_{uuid4().hex[:8]}.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('请求成功/失败/待处理：', summary['request_success'], summary['request_failed'], summary['pending'])
    print('自动回答/待复核：', summary['answered'], summary['needs_review'])
    print(f"答对/全部：{summary['correct']}/{summary['total']}；覆盖率：{summary['coverage']:.2%}")
    for field, stats in summary['checks'].items():
        print(field, f"通过{stats['passed']}/成功请求{stats['successful_requests']}；实际可检查{stats['checked']}")
    print('逐题报告：', path)
    print('环节统计：', summary_path)
    if args.html_report:
        print('HTML报告：', render_extraction_report(report, path.with_suffix('.html')))
    if demo:
        print('以上为固定模拟结果，无新增模型调用，不能作为模型成绩。')
    return 1 if not demo and summary['request_failed'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
