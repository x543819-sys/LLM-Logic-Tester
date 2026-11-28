import argparse
from html import escape
import json
from pathlib import Path

LABELS = {'off_direct_json': '关闭推理 · 直接JSON',
          'off_structured_json': '关闭推理 · 结构化JSON',
          'on_direct_json': '开启推理 · 直接JSON'}


def render(analysis, report, output):
    if analysis['run_id'] != report['run_id']:
        raise ValueError('报告与分析不是同一轮实验')
    def safe(value):
        return escape('未记录' if value is None else str(value), quote=True)
    def percentage(value):
        return '不适用' if value is None else f'{value:.2%}'
    cards = []
    for arm, summary in analysis['arms'].items():
        matched = analysis['matched_scores'][arm]
        cards.append(f'''<section class="card"><span>{LABELS[arm]}</span><h2>{percentage(matched['accuracy'])}</h2>
<p>共同成功样本：{safe(matched['correct'])}/{safe(matched['total'])}</p>
<ul><li>计划请求：{safe(summary['total'])}，成功{safe(summary['success_count'])}，失败{safe(summary['failed_count'])}</li>
<li>本组成功请求内正确率：{percentage(summary['successful_accuracy'])}</li>
<li>输出格式合规：{safe(summary['format_valid_count'])}/{safe(summary['format_checked_count'])}</li>
<li>中间结构核验：{safe(summary['intermediate_valid_count'])}/{safe(summary['intermediate_checked_count'])}（直接组不适用）</li></ul></section>''')
    rows = []
    for record in report['results']:
        arm = record['prompt_arm']
        verdict = '请求失败' if record['status'] == 'failed' else '最终字段正确' if record['is_correct'] else '最终字段错误或不可解析'
        raw = record.get('raw_answer')
        rows.append(f'''<tr data-arm="{safe(arm)}"><td>{safe(record['parent_id'])}<br>{safe(record['condition_version'])} / {safe(record['repeat_index'])}</td>
<td>{LABELS[arm]}</td><td>{safe(record.get('model_answer'))}</td><td>{safe(record['expected_answer'])}</td>
<td>{verdict}<br>{safe(record.get('scoring_error') or record.get('error_type'))}</td>
<td><details><summary>查看原始输出</summary><pre>{safe(raw)}</pre></details></td></tr>''')
    options = ''.join(f'<option value="{arm}">{label}</option>' for arm, label in LABELS.items())
    page = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>提示词与推理模式对照</title>
<style>*{box-sizing:border-box}body{margin:0;background:#f4f6fb;color:#1c2940;font:15px/1.7 system-ui,"Microsoft YaHei",sans-serif}main{max-width:1450px;margin:auto;padding:36px 24px}h1{font-size:30px;margin:8px 0}.muted{color:#61718d}.banner{padding:16px;background:#e9edff;border-left:4px solid #4c60d0;border-radius:8px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:20px;margin:24px 0}.card{padding:24px;border:1px solid #d9e0ed;border-top:5px solid #4764bd;border-radius:16px;background:white}.card span{font-size:18px}.card h2{font-size:40px;margin:12px 0 0}.card ul{padding-left:20px;color:#53617a}table{width:100%;border-collapse:collapse;background:white}th,td{padding:14px;border-bottom:1px solid #e3e8f0;text-align:left;vertical-align:top}th{background:#edf1f8}.scroll{overflow:auto;border:1px solid #d9e0ed;border-radius:12px}pre{white-space:pre-wrap;min-width:250px;max-width:450px;overflow-wrap:anywhere}select{padding:9px;border:1px solid #c9d2e2;border-radius:8px;margin:12px 0;font:inherit}footer{margin-top:24px;color:#61718d}</style><main>
<div class="muted">LLM-LOGIC-TESTER / PROMPTING CONTROL</div><h1>结构化提示词能接近原生推理吗？</h1>
<p class="muted">3道已知困难题 × 3种顺序 × 3次重复 × 3组作答方法，计划81次请求。</p>
<div class="banner">三组统一4096输出额度，用同一解析器评分final_answer。卡片主分数使用三组请求均成功的匹配样本；连接失败单独统计，不解释为模型答错。</div>'''
    if analysis.get('dataset_split') == 'fresh':
        page = page.replace('结构化提示词能接近原生推理吗？', '在新合成题上，结构化提示词表现如何？')
        page = page.replace('3道已知困难题 × 3种顺序 × 3次重复 × 3组作答方法，计划81次请求。',
                            '12道新合成题 × 3组作答方法，每题每组一次，计划36次请求。')
    page += '<div class="cards">' + ''.join(cards) + '</div>'
    page += '<h3>逐次记录与原始输出</h3><select id="arm"><option value="">全部组别</option>' + options + '</select><p id="count" class="muted"></p><div class="scroll"><table><thead><tr><th>题目/版本/重复</th><th>组别</th><th>最终字段</th><th>标准答案</th><th>结果</th><th>原始JSON</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>'
    page += '<footer>' + safe(analysis['limitation']) + '<br>格式合规与最终答案分别计分。结构核验不会把程序计算的答案替换为模型答案。三组新协议的成绩不与旧纯文本整段评分直接混算。</footer></main>'
    page += '''<script>const rows=[...document.querySelectorAll('tbody tr')];function filter(){const arm=document.getElementById('arm').value;let n=0;for(const row of rows){row.hidden=!!arm&&row.dataset.arm!==arm;if(!row.hidden)n++;}document.getElementById('count').textContent='显示 '+n+' / '+rows.length+' 次请求';}document.getElementById('arm').addEventListener('change',filter);filter();</script></html>'''
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(page, encoding='utf-8')
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('analysis', type=Path)
    parser.add_argument('report', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(render(json.loads(args.analysis.read_text(encoding='utf-8')),
                 json.loads(args.report.read_text(encoding='utf-8')), args.output))
