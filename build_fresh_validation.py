"""提示词冻结后的12道新合成题；答案预先指定，随后进行结构核验。"""
import copy
from functools import lru_cache
import hashlib
from itertools import permutations
import json
import random
from pathlib import Path
from check_dataset import check_dataset
from prompting_protocol import ARMS

SEED = 2026112805
# 前者按排序方向排在后者之前。position从1开始，pair是两个对象的下标。
SPECS = [
    ('arrival', ['青禾','白川','远舟','星野','南溪','北岚','秋原'], [(0,1),(1,2),(2,3),(2,4),(3,5),(4,5),(5,6)], 3, None, '远舟', '顺序推理'),
    ('height', ['阿悠','阿锦','阿沐','阿晴','阿安','阿启','阿澈'], [(0,2),(1,2),(2,3),(3,4),(4,5),(5,6)], 5, None, '阿安', '顺序推理'),
    ('weight', ['银盒','铜盒','铁盒','木盒','纸盒','布盒','石盒'], [(0,1),(1,2),(3,4),(4,5),(2,6),(5,6)], None, (0,2), '银盒', '顺序推理'),
    ('arrival', ['春岚','夏禾','秋川','冬宁','晓舟','暮云','晴原'], [(0,3),(3,1),(1,5),(5,2),(2,6),(6,4),(0,1),(3,2),(1,6)], 6, None, '晴原', '顺序推理'),
    ('height', ['甲松','乙竹','丙杉','丁柏','戊槐','己榆','庚枫'], [(0,2),(1,2),(2,3),(3,4),(4,5),(5,6)], 2, None, '无法确定', '条件不足'),
    ('weight', ['赤匣','橙匣','金匣','翠匣','蓝匣','靛匣','紫匣'], [(0,1),(0,2),(1,3),(2,3),(3,4),(4,5),(5,6)], None, (1,2), '无法确定', '条件不足'),
    ('arrival', ['海宁','江川','湖月','泉禾','溪舟','雨岚','雪原'], [(0,1),(1,2),(3,4),(4,5),(2,6),(5,6)], 4, None, '无法确定', '条件不足'),
    ('height', ['林一','林二','林三','林四','林五','林六','林七'], [(0,3),(1,3),(2,4),(3,5),(4,5),(5,6)], None, (1,2), '无法确定', '条件不足'),
    ('arrival', ['晓安','晓宁','晓禾','晓川','晓舟','晓岚','晓原'], [(0,1),(1,2),(2,0),(2,3),(3,4),(4,5),(5,6)], 4, None, '条件矛盾', '条件矛盾'),
    ('height', ['墨松','墨竹','墨杉','墨柏','墨槐','墨榆','墨枫'], [(0,1),(1,2),(2,3),(4,5),(5,4),(5,6)], None, (0,2), '条件矛盾', '条件矛盾'),
    ('weight', ['一号包','二号包','三号包','四号包','五号包','六号包','七号包'], [(0,2),(2,4),(4,6),(6,1),(1,3),(3,5),(5,0)], 7, None, '条件矛盾', '条件矛盾'),
    ('weight', ['南箱','北箱','东箱','西箱','中箱','上箱','下箱'], [(0,1),(1,2),(2,3),(3,4),(4,5),(5,6),(1,5),(6,2)], None, (0,1), '条件矛盾', '条件矛盾'),
]
DOMAINS = {
    'arrival': ('从早到晚', '到达时间互不相同', '早到', '晚到', '更早到'),
    'height': ('从高到低', '高度互不相同', '高', '矮', '更高'),
    'weight': ('从重到轻', '重量互不相同', '重', '轻', '更重'),
}


def build_questions():
    questions = []
    for i, (domain, people, edges, position, pair, answer, category) in enumerate(SPECS, 1):
        basis, distinct, forward, backward, comparison = DOMAINS[domain]
        clauses = [f'{people[b]}比{people[a]}{backward}' if j % 2 else f'{people[a]}比{people[b]}{forward}'
                   for j, (a, b) in enumerate(edges)]
        random.Random(SEED + i).shuffle(clauses)
        query = (f'按{basis}排列，排在第{position}位的对象是哪个？' if position else
                 f'仅比较{people[pair[0]]}和{people[pair[1]]}，哪个{comparison}？')
        text = (f"对象为{'、'.join(people)}，它们的{distinct}。条件：{'；'.join(clauses)}。"
                f'{query}仅依据全部给定条件作答；所问答案不能唯一确定时回答无法确定，全部条件不能同时成立时回答条件矛盾。')
        verification = {'people': people, 'constraints': [[people[a], people[b]] for a,b in edges],
                        'relation_description': basis}
        if position:
            verification['target_position'] = position
        else:
            verification['target_pair'] = [people[index] for index in pair]
        questions.append(dict(id=f'fresh_{i:03}', question=text, answer=answer, category=category,
                              domain=domain, verification=verification, source='新构造的合成题，手工指定答案后枚举核验'))
    return questions


@lru_cache(maxsize=128)
def canonical_signature(people, edges, position, pair):
    n = len(people)
    lookup = {p: i for i,p in enumerate(people)}
    reachable = [[False] * n for _ in range(n)]
    for a,b in edges:
        reachable[lookup[a]][lookup[b]] = True
    for k in range(n):
        for i in range(n):
            for j in range(n):
                reachable[i][j] = reachable[i][j] or (reachable[i][k] and reachable[k][j])
    closure = [(i,j) for i in range(n) for j in range(n) if reachable[i][j]]
    best = None
    for mapping in permutations(range(n)):
        mapped = tuple(sorted((mapping[i],mapping[j]) for i,j in closure))
        query = ('position', position) if pair is None else ('pair', tuple(sorted(mapping[lookup[p]] for p in pair)))
        signature = (n, mapped, query)
        if best is None or signature < best:
            best = signature
    return best


def signature(question):
    v = question['verification']
    return canonical_signature(tuple(v['people']), tuple(map(tuple,v['constraints'])),
                               v.get('target_position'), tuple(v['target_pair']) if 'target_pair' in v else None)


def audit_novelty(fresh, previous):
    old = {signature(q) for q in previous}
    new = [signature(q) for q in fresh]
    if len(set(new)) != len(new) or any(s in old for s in new):
        raise ValueError('新题含等价约束图及查询的重复题')
    return {'new_questions': len(fresh), 'previous_questions': len(previous),
            'constraint_graph_query_duplicates': 0,
            'note': '按传递闭包和查询做重命名同构检查，不保证训练数据去污染或跨任务泛化。'}


def build_trials(questions):
    trials = []
    for question in questions:
        for arm, config in ARMS.items():
            trial = copy.deepcopy(question)
            trial.update(id=f"{question['id']}_{arm}", parent_id=question['id'], paired_trial_id=question['id'],
                         condition_version='fresh', repeat_index=1, prompt_arm=arm, thinking_mode=config['thinking'])
            trials.append(trial)
    random.Random(SEED).shuffle(trials)
    return trials


if __name__ == '__main__':
    root = Path(__file__).parent
    questions = build_questions()
    check_dataset(questions, require_verification=True)
    previous = json.loads((root/'questions.json').read_text(encoding='utf-8'))
    previous += json.loads((root/'datasets/test.json').read_text(encoding='utf-8'))
    audit = audit_novelty(questions, previous)
    directory = root/'datasets'
    fresh_raw = json.dumps(questions, ensure_ascii=False, indent=2) + '\n'
    (directory/'fresh_questions.json').write_text(fresh_raw, encoding='utf-8')
    trials = build_trials(questions)
    for trial in trials:
        trial['fresh_questions_sha256'] = hashlib.sha256(fresh_raw.encode('utf-8')).hexdigest()
    (directory/'fresh_validation.json').write_text(json.dumps(trials, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    (root/'experiments/fresh_novelty_audit_20261128.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('新题核验及去重检查通过，已固定12题、36次三组请求。')
