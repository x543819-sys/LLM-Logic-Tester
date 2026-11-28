"""只置换条件顺序，不改动条件、提问、对象或答案。"""
import copy
import hashlib
import json
import random
from pathlib import Path
from check_dataset import check_dataset


def build_variants(questions, seed=20261128):
    variants = []
    rng = random.Random(seed)
    for question in questions:
        prefix, rest = question['question'].split('给定条件：', 1)
        condition_text, suffix = rest.split('。', 1)
        conditions = condition_text.split('；')
        edges = question['verification']['constraints']
        if conditions != [f'{a}比{b}早到' for a, b in edges]:
            raise ValueError(f"题面条件与结构化条件不一致：{question['id']}")
        original = tuple(range(len(conditions)))
        seen = {original}
        orders = []
        candidates = [tuple(reversed(original))]
        for _ in range(100):
            candidate = list(original)
            rng.shuffle(candidate)
            candidates.append(tuple(candidate))
        for order in candidates:
            if order in seen:
                continue
            seen.add(order)
            orders.append(order)
            if len(orders) == 2:
                break
        for index, order in enumerate(orders, 1):
            variant = copy.deepcopy(question)
            variant.update(id=f"{question['id']}_order_{index}", parent_id=question['id'],
                           variant=f'order_{index}', perturbation_seed=seed)
            variant['question'] = prefix + '给定条件：' + '；'.join(conditions[i] for i in order) + '。' + suffix
            variant['verification']['constraints'] = [edges[i] for i in order]
            variants.append(variant)
    return variants


if __name__ == '__main__':
    directory = Path(__file__).parent / 'datasets'
    source = directory / 'test.json'
    questions = json.loads(source.read_text(encoding='utf-8'))
    variants = build_variants(questions)
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    for variant in variants:
        variant['parent_dataset_sha256'] = source_hash
    check_dataset(variants, require_verification=True)
    target = directory / 'test_order_variants.json'
    target.write_text(json.dumps(variants, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'已生成{len(variants)}个不同于原题的条件顺序变体：{target}')
