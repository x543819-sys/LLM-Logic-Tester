from itertools import permutations


def verify_order(people, constraints, target_position):
    """target_position 从1开始：3表示查询第三位。"""
    if len(set(people)) != len(people):
        raise ValueError("人物名称不能重复")

    if not 1 <= target_position <= len(people):
        raise ValueError("查询位置超出范围")

    for earlier, later in constraints:
        if earlier not in people or later not in people:
            raise ValueError("条件中出现了未定义的人物")

    valid_orders = []

    for order in permutations(people):
        positions = {
            person: index
            for index, person in enumerate(order)
        }

        if all(
            positions[earlier] < positions[later]
            for earlier, later in constraints
        ):
            valid_orders.append(order)

    possible_answers = sorted({
        order[target_position - 1]
        for order in valid_orders
    })

    if not valid_orders:
        answer = "条件矛盾"
    elif len(possible_answers) == 1:
        answer = possible_answers[0]
    else:
        answer = "无法确定"

    return {
        "answer": answer,
        "valid_order_count": len(valid_orders),
        "possible_answers": possible_answers
    }


if __name__ == "__main__":
    people = ["小吴", "小陈", "小周", "小赵", "小林"]

    base_constraints = [
        ("小吴", "小陈"),
        ("小周", "小林"),
        ("小陈", "小林"),
        ("小周", "小赵"),
        ("小赵", "小林")
    ]

    cases = [
        ("唯一答案", base_constraints + [("小陈", "小周")], "小周"),
        ("条件不足", base_constraints, "无法确定"),
        ("条件矛盾", base_constraints + [("小陈", "小吴")], "条件矛盾")
    ]

    for name, constraints, expected in cases:
        result = verify_order(people, constraints, target_position=3)

        assert result["answer"] == expected, f"{name}核验失败"
        print(name, "检查通过：", result)