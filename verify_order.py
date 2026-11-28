from itertools import permutations


def verify_order(people, constraints, target_position=None, *, target_pair=None):
    """关系表示从前到后的排序；查询一个位置，或指定两者中谁靠前。"""
    if not isinstance(people, (list, tuple)) or not 1 <= len(people) <= 8:
        raise ValueError("枚举核验仅支持1至8个对象")
    if any(not isinstance(person, str) or not person.strip() for person in people):
        raise ValueError("对象名称必须为非空字符串")
    if len(set(people)) != len(people):
        raise ValueError("人物名称不能重复")

    if (target_position is None) == (target_pair is None):
        raise ValueError("必须且只能指定查询位置或比较对象")
    if target_position is not None and (
        type(target_position) is not int or not 1 <= target_position <= len(people)
    ):
        raise ValueError("查询位置超出范围")
    if target_pair is not None and (
        not isinstance(target_pair, (list, tuple)) or len(target_pair) != 2
        or any(person not in people for person in target_pair)
        or target_pair[0] == target_pair[1]
    ):
        raise ValueError("比较对象必须是两个不同的已定义对象")

    if not isinstance(constraints, (list, tuple)):
        raise ValueError("条件必须为关系列表")
    for relation in constraints:
        if not isinstance(relation, (list, tuple)) or len(relation) != 2:
            raise ValueError("每条关系必须包含两个对象")
        earlier, later = relation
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

    if target_pair is not None:
        possible_answers = sorted({
            min(target_pair, key=order.index) for order in valid_orders
        })
    else:
        possible_answers = sorted({
            order[target_position - 1] for order in valid_orders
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
