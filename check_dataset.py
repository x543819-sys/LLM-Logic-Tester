import json
from pathlib import Path
from verify_order import verify_order


def check_dataset(questions):
    checked_count = 0
    skipped_count = 0
    seen_ids = set()

    for question in questions:
        question_id = question["id"]

        if question_id in seen_ids:
            raise ValueError(f"题目编号重复：{question_id}")
        seen_ids.add(question_id)

        verification = question.get("verification")

        if verification is None:
            skipped_count += 1
            continue

        result = verify_order(
            people=verification["people"],
            constraints=verification["constraints"],
            target_position=verification["target_position"]
        )

        if result["answer"] != question["answer"]:
            raise ValueError(
                f"{question_id} 标准答案不一致："
                f"题库填写 {question['answer']}，"
                f"程序核验 {result['answer']}"
            )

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