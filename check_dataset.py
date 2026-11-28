import json
from pathlib import Path
from verify_order import verify_order


def check_dataset(questions, *, require_verification=False):
    if not isinstance(questions, list) or not questions:
        raise ValueError("题库必须是非空列表")
    checked_count = 0
    skipped_count = 0
    seen_ids = set()

    for question in questions:
        if not isinstance(question, dict):
            raise ValueError("每道题必须是JSON对象")
        for field in ("id", "question", "answer", "category"):
            if not isinstance(question.get(field), str) or not question[field].strip():
                raise ValueError(f"题目字段缺失或为空：{field}")
        question_id = question["id"]

        if question_id in seen_ids:
            raise ValueError(f"题目编号重复：{question_id}")
        seen_ids.add(question_id)

        verification = question.get("verification")

        if verification is None:
            if require_verification:
                raise ValueError(f"题目尚未配置核验：{question_id}")
            skipped_count += 1
            continue
        if not isinstance(verification, dict):
            raise ValueError(f"核验字段必须是JSON对象：{question_id}")

        result = verify_order(
            people=verification["people"],
            constraints=verification["constraints"],
            target_position=verification.get("target_position"),
            target_pair=verification.get("target_pair")
        )

        if result["answer"] != question["answer"]:
            raise ValueError(
                f"{question_id} 标准答案不一致："
                f"题库填写 {question['answer']}，"
                f"程序核验 {result['answer']}"
            )
        expected_category = (
            result["answer"] if result["answer"] == "条件矛盾"
            else "条件不足" if result["answer"] == "无法确定"
            else "顺序推理"
        )
        if question["category"] != expected_category:
            raise ValueError(f"题目类别不一致：{question_id} 应为 {expected_category}")

        checked_count += 1
        print(question_id, "标准答案核验通过：", result["answer"])

    print("已核验题数：", checked_count)
    print("未配置核验的题数：", skipped_count)

    return {
        "checked": checked_count,
        "skipped": skipped_count
    }


if __name__ == "__main__":
    data_path = Path(__file__).parent / "questions.json"

    with open(data_path, "r", encoding="utf-8") as file:
        questions = json.load(file)

    check_dataset(questions)
