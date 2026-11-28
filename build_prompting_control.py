import copy
import hashlib
import json
import random
from pathlib import Path
from check_dataset import check_dataset
from prompting_protocol import ARMS

SEED = 2026112804


def build_plan(source):
    if len(source) != 27 or len({q['id'] for q in source}) != 27:
        raise ValueError('需要27次原始重复请求计划')
    trials = []
    for question in source:
        for arm, config in ARMS.items():
            trial = copy.deepcopy(question)
            trial.update(id=f"{question['id']}_{arm}", paired_trial_id=question['id'],
                         thinking_mode=config['thinking'], prompt_arm=arm, prompting_randomization_seed=SEED)
            trials.append(trial)
    random.Random(SEED).shuffle(trials)
    return trials


if __name__ == '__main__':
    directory = Path(__file__).parent / 'datasets'
    source = directory / 'repeat_control.json'
    trials = build_plan(json.loads(source.read_text(encoding='utf-8')))
    for trial in trials:
        trial['repeat_plan_sha256'] = hashlib.sha256(source.read_bytes()).hexdigest()
    check_dataset(trials, require_verification=True)
    output = directory / 'prompting_control.json'
    output.write_text(json.dumps(trials, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('已固定81次提示词对照请求：', output)
