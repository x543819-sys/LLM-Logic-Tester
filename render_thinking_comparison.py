import argparse
from html import escape
import json
from pathlib import Path


def render(analysis, report, output):
    if analysis['run_id'] != report['run_id']:
        raise ValueError('对比分析与原始报告不属于同一次运行')
    def safe(value):
        return escape(str(value), quote=True)
    off, on = analysis['modes']['disabled'], analysis['modes']['enabled']
    cards = []
    for mode, label, summary in [('disabled', '关闭推理', off), ('enabled', '开启推理', on)]:
        telemetry = summary['telemetry']
        milliseconds = telemetry.get('mean_latency_ms')
        latency = '未记录' if milliseconds is None else f'{milliseconds/1000:.2f}秒'
        cards.append(f'''<section class="card {mode}"><span>{label}</span><h2>{summary['accuracy']:.2%}</h2>
<p>严格正确 {safe(summary['correct_count'])} / {safe(summary['total'])}</p>
<ul><li>请求失败：{safe(summary['failed_count'])}；截断：{safe(summary['truncated_count'])}</li>
<li>重复回答变化：{safe(summary['variable_complete_cells'])} / {safe(summary['complete_cells'])} 个完整题面</li>
<li>客户端平均耗时：{latency}</li><li>API返回总Token：{safe(telemetry.get('total_tokens'))}</li></ul></section>''')
    families = ''.join(f"<tr><td>{safe(parent)}</td><td>{safe(off['family_accuracy'][parent]['correct'])}/9</td><td>{safe(on['family_accuracy'][parent]['correct'])}/9</td></tr>" for parent in off['family_accuracy'])
    rows = []
    for record in report['results']:
        mode = record['thinking_mode']
        verdict = '请求失败' if record['status'] == 'failed' else '答对' if record['is_correct'] else '答错'
        rows.append(f'''<tr data-mode="{safe(mode)}"><td>{safe(record['parent_id'])}<br>{safe(record['condition_version'])} / 第{safe(record['repeat_index'])}次</td>
<td>{'开启' if mode == 'enabled' else '关闭'}</td><td>{safe(record.get('model_answer'))}</td><td>{safe(record['expected_answer'])}</td><td>{verdict}</td></tr>''')
    page = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>推理模式对照结果</title>
<style>*{box-sizing:border-box}body{margin:0;background:#f4f6fb;color:#1c2940;font:15px/1.7 system-ui,"Microsoft YaHei",sans-serif}main{max-width:1180px;margin:auto;padding:36px 24px}h1{font-size:30px;margin:8px 0}.muted{color:#61718d}.banner{padding:16px;background:#e9edff;border-left:4px solid #4c60d0;border-radius:8px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:20px;margin:24px 0}.card{padding:24px;border:1px solid #d9e0ed;border-radius:16px;background:white}.card span{font-size:18px}.card h2{font-size:44px;margin:12px 0 0}.enabled{border-top:5px solid #27856b}.disabled{border-top:5px solid #8795b1}.card ul{padding-left:20px;color:#53617a}table{width:100%;border-collapse:collapse;background:white}th,td{padding:14px;border-bottom:1px solid #e3e8f0;text-align:left;vertical-align:top}th{background:#edf1f8}.scroll{overflow:auto;border:1px solid #d9e0ed;border-radius:12px}.details td:nth-child(3){max-width:500px;overflow-wrap:anywhere}select{padding:9px;border:1px solid #c9d2e2;border-radius:8px;margin:12px 0;font:inherit}footer{margin-top:24px;color:#61718d}</style><main>
<div class="muted">LLM-LOGIC-TESTER / CONTROLLED COMPARISON</div><h1>开启推理后，表现如何变化？</h1>
<p class="muted">3道已知困难题 × 3种条件顺序 × 3次重复 × 2种模式，共54次随机交错请求。</p>
<div class="banner">两组统一4096输出额度，固定v2提示词和严格评分，只切换推理开关。结果仅适用于本轮小样本，不代表整体准确率。</div>'''
    page += '<div class="cards">' + ''.join(cards) + '</div>'
    page += '<h3>按原题汇总</h3><div class="scroll"><table><tr><th>题目</th><th>关闭推理</th><th>开启推理</th></tr>' + families + '</table></div>'
    page += '<h3>查看逐次回答</h3><select id="mode"><option value="">两组全部回答</option><option value="disabled">只看关闭推理</option><option value="enabled">只看开启推理</option></select><p id="count" class="muted"></p><div class="scroll"><table class="details"><thead><tr><th>题目/版本/重复</th><th>推理模式</th><th>模型最终回答</th><th>标准答案</th><th>严格结果</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>'
    page += '<footer>' + safe(analysis['limitation']) + '<br>耗时不含落盘；Token为API返回统计，不估算货币费用。推理文本不保存，最终回答原样保留。</footer></main>'
    page += '''<script>const rows=[...document.querySelectorAll('tbody tr')];function filter(){const mode=document.getElementById('mode').value;let n=0;for(const row of rows){row.hidden=!!mode&&row.dataset.mode!==mode;if(!row.hidden)n++;}document.getElementById('count').textContent='显示 '+n+' / '+rows.length+' 次请求';}document.getElementById('mode').addEventListener('change',filter);filter();</script></html>'''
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
