"""针对已发现不稳定的3题，构造3版本×3重复的探索性对照。"""
import copy
import hashlib
import json
import random
from pathlib import Path
from check_dataset import check_dataset

SELECTED = ('test_001', 'test_002', 'test_004')
SEED = 2026112802


def build_trials(originals, variants, seed=SEED):
    original_map = {q['id']: q for q in originals}
    variant_map = {q['id']: q for q in variants}
    trials = []
    for parent_id in SELECTED:
        versions = [('original', original_map[parent_id])]
        versions += [(f'order_{i}', variant_map[f'{parent_id}_order_{i}']) for i in (1, 2)]
        for version, source in versions:
            for repeat in range(1, 4):
                trial = copy.deepcopy(source)
                trial.update(id=f'{parent_id}_{version}_repeat_{repeat}', parent_id=parent_id,
                             condition_version=version, repeat_index=repeat, source_id=source['id'])
                trials.append(trial)
    random.Random(seed).shuffle(trials)
    return trials


if __name__ == '__main__':
    directory = Path(__file__).parent / 'datasets'
    original_path, variants_path = directory / 'test.json', directory / 'test_order_variants.json'
    trials = build_trials(json.loads(original_path.read_text(encoding='utf-8')),
                          json.loads(variants_path.read_text(encoding='utf-8')))
    for trial in trials:
        trial['control_randomization_seed'] = SEED
        trial['source_hashes'] = {
            'original': hashlib.sha256(original_path.read_bytes()).hexdigest(),
            'variants': hashlib.sha256(variants_path.read_bytes()).hexdigest(),
        }
    check_dataset(trials, require_verification=True)
    target = directory / 'repeat_control.json'
    target.write_text(json.dumps(trials, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('已生成27次交错请求的固定计划：', target)
