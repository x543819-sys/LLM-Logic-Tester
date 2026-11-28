import copy
import hashlib
import json
import random
from pathlib import Path
from check_dataset import check_dataset

SEED = 2026112803


def build_plan(repeat_trials):
    if len(repeat_trials) != 27 or len({q['id'] for q in repeat_trials}) != 27:
        raise ValueError('需要27次不重复的原始对照请求计划')
    trials = []
    for source in repeat_trials:
        for mode in ('disabled', 'enabled'):
            trial = copy.deepcopy(source)
            trial.update(id=f"{source['id']}_thinking_{mode}", paired_trial_id=source['id'],
                         thinking_mode=mode, thinking_randomization_seed=SEED)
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
    output = directory / 'thinking_control.json'
    output.write_text(json.dumps(trials, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('已生成54次模式对照计划：', output)
