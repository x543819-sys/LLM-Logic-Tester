# 列表保存多道题，每道题仍是一个字典
import json
from pathlib import Path
import os
import argparse
from check_dataset import check_dataset
PROMPTS = {
    "v1": (
        "请仅根据题目给出的条件解答逻辑题。"
        "如果能唯一确定答案，只输出人名或物品名称；"
        "如果存在多个可能答案，输出：无法确定；"
        "如果条件互相矛盾，输出：条件矛盾。"
        "不要添加解释或标点。"
    ),
    "v2": (
        "请仅根据题目给出的条件解答逻辑题。"
        "注意比较方向，整合全部条件及其传递关系。"
        "判断题目所问的答案是否唯一；"
        "即使完整顺序不唯一，所问位置的人或物品仍可能唯一。"
        "条件互相矛盾时输出：条件矛盾；"
        "存在多个可能答案时输出：无法确定；"
        "答案唯一时只输出对应的人名或物品名称。"
        "不要添加解释或标点。"
    )
}

PROMPT_VERSION = "v2"
SYSTEM_PROMPT = PROMPTS[PROMPT_VERSION]
import hashlib
from eval_runner import RequestFailure, run_evaluation
from model_client import make_answerer
from render_report import render_report
from prompting_protocol import ARMS, VERSION as JSON_PROTOCOL_VERSION, prompt_for, score_json_answer
from scoring import score_answer


def main():
    parser = argparse.ArgumentParser(description="逻辑推理自动化评测")
    parser.add_argument("--check-only", action="store_true", help="只检查题库，不调用模型")
    parser.add_argument("--demo", action="store_true", help="模拟第二题请求失败，不调用模型")
    parser.add_argument("--prompt-version", choices=tuple(PROMPTS), default=PROMPT_VERSION)
    parser.add_argument("--split", choices=("dev", "test", "order", "repeat", "thinking", "prompting", "fresh"), default="dev",
                        help="dev开发题，test留出题，order顺序变体，repeat重复对照")
    parser.add_argument("--report-dir", type=Path, default=Path(__file__).parent / "reports")
    parser.add_argument("--resume-report", type=Path, help="从已有报告的逐题记录继续，不重试已记录题目")
    parser.add_argument("--html-report", action="store_true", help="同时生成本地HTML报告")
    parser.add_argument("--thinking", choices=("disabled", "enabled", "per-trial"), default="disabled")
    parser.add_argument("--max-tokens", type=int, default=256)
    args = parser.parse_args()
    data_path = Path(__file__).parent / {
        "dev": "questions.json", "test": "datasets/test.json",
        "order": "datasets/test_order_variants.json", "repeat": "datasets/repeat_control.json",
        "thinking": "datasets/thinking_control.json", "prompting": "datasets/prompting_control.json", "fresh": "datasets/fresh_validation.json"
    }[args.split]
    raw_data = data_path.read_bytes()
    questions = json.loads(raw_data.decode("utf-8-sig"))
    if not isinstance(questions, list) or not questions:
        raise ValueError("题库必须是非空列表")
    for question in questions:
        if not isinstance(question, dict):
            raise ValueError("每道题必须是JSON对象")
        for field in ("id", "question", "answer", "category"):
            if not isinstance(question.get(field), str) or not question[field].strip():
                raise ValueError(f"题目字段缺失或为空：{field}")
    print("成功读取题目数：", len(questions))
    print("题集：", args.split)
    dataset_check = check_dataset(questions, require_verification=True)
    if args.check_only:
        print("题库检查完成，未调用模型")
        return 0

    prompt = PROMPTS[args.prompt_version]
    scorer = score_answer
    if args.split in ('prompting', 'fresh'):
        if args.thinking != 'per-trial' or args.max_tokens != 4096:
            raise ValueError('提示词对照需使用--thinking per-trial --max-tokens 4096')
        prompt = prompt_for
        scorer = score_json_answer
    if args.demo:
        print("模拟演示：答案取自题库，第二题故意请求失败；不是模型评测成绩。")
        def answer_fn(question):
            if question["id"] == questions[1 if len(questions) > 1 else 0]["id"]:
                raise RequestFailure("SimulatedTimeout")
            if args.split in ('prompting', 'fresh'):
                return json.dumps({'final_answer': question['answer']}, ensure_ascii=False)
            return question["answer"]
    else:
        api_key = os.environ.get("DEEPSEEK_API_KEY")
        if not api_key:
            raise ValueError("请先设置 DEEPSEEK_API_KEY")
        answer_fn = make_answerer(api_key, prompt, thinking=args.thinking, max_tokens=args.max_tokens)

    metadata = {
        "run_type": "mock" if args.demo else "api",
        "model": "mock" if args.demo else "deepseek-flash",
        "prompt_version": JSON_PROTOCOL_VERSION if args.split in ('prompting', 'fresh') else args.prompt_version,
        "prompt": 'per_trial' if args.split in ('prompting', 'fresh') else prompt,
        "dataset_split": args.split,
        "dataset_file": data_path.name,
        "dataset_sha256": hashlib.sha256(raw_data).hexdigest(),
        "dataset_check": dataset_check,
        "request_config": None if args.demo else {
            "max_tokens": args.max_tokens, "thinking": args.thinking, "timeout": 60, "max_retries": 0
        }
    }
    if args.split in ('prompting', 'fresh'):
        metadata['scoring_protocol'] = JSON_PROTOCOL_VERSION
        metadata['prompt_templates'] = ARMS
    report, output_path = run_evaluation(questions, answer_fn, args.report_dir, metadata,
                                         resume_from=args.resume_report, scorer=scorer)
    print("总题数：", report["total"])
    print("请求成功：", report["success_count"], "请求失败：", report["failed_count"],
          "尚未处理：", report["pending_count"])
    print("正确题数：", report["correct_count"])
    print(f"全题集准确率（正确/总题数）：{report['accuracy']:.2%}")
    if report.get("normalized_accuracy") is not None:
        print(f"规范化准确率（辅助指标）：{report['normalized_accuracy']:.2%}")
    if report.get("format_valid_rate") is not None:
        print(f"输出格式合规率：{report['format_valid_rate']:.2%}")
    conditional = report["successful_accuracy"]
    print("成功请求内准确率：", f"{conditional:.2%}" if conditional is not None else "无成功请求，不适用")
    print("按类别统计：")
    for category, stats in report["category_stats"].items():
        print(f"{category}：{stats['correct_count']}/{stats['total']}，"
              f"请求失败 {stats['failed_count']}，全题集准确率 {stats['accuracy']:.2%}")
    print("错题明细（不含请求失败）：")
    for result in report["results"]:
        if result["status"] == "success" and result["is_correct"] is False:
            print(result["id"], "模型答案：", result["model_answer"],
                  "标准答案：", result["expected_answer"])
    print("评测结果已保存到：", output_path)
    print("逐题记录已保存到：", output_path.parent / report["progress_file"])
    if args.html_report:
        print("HTML报告：", render_report(report, output_path.with_suffix(".html")))
    if args.demo:
        print("以上为模拟结果，不代表真实模型能力。")
    return 1 if not args.demo and report["failed_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
