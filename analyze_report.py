import json
from pathlib import Path

base_dir = Path(__file__).parent

# 读取之前保存的真实评测报告
report_path = (
    base_dir / "reports" / "results_20261113_140517_443361.json"
)

with open(report_path, "r", encoding="utf-8") as file:
    report = json.load(file)

# 旧报告没有类别，从当前题库按编号补充
with open(base_dir / "questions.json", "r", encoding="utf-8") as file:
    questions = json.load(file)

question_map = {}

for question in questions:
    question_id = question["id"]
    if question_id in question_map:
        raise ValueError(f"题目编号重复：{question_id}")
    question_map[question_id] = question

category_stats = {}

for result in report["results"]:
    question = question_map[result["id"]]

    # 防止用修改后的题目解释旧成绩
    if (
        question["question"] != result["question"]
        or question["answer"] != result["expected_answer"]
    ):
        raise ValueError(f"题目或标准答案已改变：{result['id']}")

    category = question["category"]

    if category not in category_stats:
        category_stats[category] = {"total": 0, "correct": 0}

    category_stats[category]["total"] += 1

    if result["is_correct"]:
        category_stats[category]["correct"] += 1

for category, stats in category_stats.items():
    stats["accuracy"] = stats["correct"] / stats["total"]
    print(
        f"{category}：{stats['correct']}/{stats['total']}，"
        f"准确率 {stats['accuracy']:.2%}"
    )