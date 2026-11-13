# 列表保存多道题，每道题仍是一个字典
import json
from pathlib import Path
import os
from openai import OpenAI
from datetime import datetime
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
parser = argparse.ArgumentParser(description="逻辑推理自动化评测")
parser.add_argument(
    "--check-only",
    action="store_true",
    help="只检查题库，不调用模型"
)
args = parser.parse_args()
# 找到 main.py 所在文件夹中的题库
data_path = Path(__file__).parent / "questions.json"

with open(data_path, "r", encoding="utf-8") as file:
    questions = json.load(file)

print("成功读取题目数：", len(questions))
dataset_check = check_dataset(questions)
if args.check_only:
    print("题库检查完成，未调用模型")
    raise SystemExit(0)
api_key = os.environ.get("DEEPSEEK_API_KEY")

if not api_key:
    raise ValueError("请先设置 DEEPSEEK_API_KEY")

client = OpenAI(
    api_key=api_key,
    base_url="https://api.deepseek.com",
    timeout=60.0,
    max_retries=0
)

model_answers = []

for question in questions:
    print("正在请求：", question["id"])

    response = client.chat.completions.create(
        model="deepseek-flash",
        messages=[
            {
                "role": "system",
                "content": SYSTEM_PROMPT
            },
            {
                "role": "user",
                "content": question["question"]
            }
        ],
        max_tokens=256,
        extra_body={"thinking": {"type": "disabled"}}
    )

    answer = response.choices[0].message.content

    if answer is None or not answer.strip():
        raise ValueError(f"题目 {question['id']} 返回了空答案")

    model_answers.append(answer.strip())
if len(questions) != len(model_answers):
    raise ValueError("题目数与回答数不一致，请检查是否有遗漏")
correct_count = 0
results = []  # 存放每道题的评测结果

for question, model_answer in zip(questions, model_answers):
    is_correct = model_answer == question["answer"]
    results.append({
        "id": question["id"],
        "category": question["category"],
        "question": question["question"],
        "expected_answer": question["answer"],
        "model_answer": model_answer,
        "is_correct": is_correct
    })

    if is_correct:
        correct_count += 1

    print(question["id"], "模型答案：", model_answer, "是否正确：", is_correct)

total = len(questions)
accuracy = correct_count / total

print("总题数：", total)
print("正确题数：", correct_count)
print(f"准确率：{accuracy:.2%}")
category_stats = {}

for result in results:
    category = result["category"]

    # 第一次遇到这个类别时，创建计数器
    if category not in category_stats:
        category_stats[category] = {
            "total": 0,
            "correct": 0
        }

    category_stats[category]["total"] += 1

    if result["is_correct"]:
        category_stats[category]["correct"] += 1

print("\n按类别统计：")

for category, stats in category_stats.items():
    stats["accuracy"] = stats["correct"] / stats["total"]

    print(
        f"{category}："
        f"{stats['correct']}/{stats['total']}，"
        f"准确率 {stats['accuracy']:.2%}"
    )
report = {
    "run_type": "api",
    "model": "deepseek-flash",
    "total": total,
    "correct_count": correct_count,
    "accuracy": accuracy,
    "results": results,
    "category_stats": category_stats,
    "prompt_version": PROMPT_VERSION,
    "dataset_split": "dev",
    "dataset_check": dataset_check,
}

# 创建专门存放评测报告的文件夹
report_dir = Path(__file__).parent / "reports"
report_dir.mkdir(exist_ok=True)

# 例如：20261111_143025_123456，每次运行生成一个新文件
run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

report["run_id"] = run_id
report["prompt"] = SYSTEM_PROMPT

output_path = report_dir / f"results_{run_id}.json"

with open(output_path, "w", encoding="utf-8") as file:
    json.dump(report, file, ensure_ascii=False, indent=2)

print("评测结果已保存到：", output_path)
print("\n错题明细：")

for result in results:
    if not result["is_correct"]:
        print("题目编号：", result["id"])
        print("题目：", result["question"])
        print("模型答案：", result["model_answer"])
        print("标准答案：", result["expected_answer"])
        print("---")