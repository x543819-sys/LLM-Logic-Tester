"""生成无需服务端或外部资源的本地HTML报告。"""
import argparse
from html import escape
import json
from pathlib import Path


def render_report(report, output_path):
    def safe(value):
        if isinstance(value, bool):
            return '是' if value else '否'
        return escape('未记录' if value is None else str(value), quote=True)

    def percentage(value):
        return '未记录' if value is None else f'{value:.2%}'

    rows = []
    for result in report['results']:
        failed = result.get('status', 'success') == 'failed'
        status = 'failed' if failed else 'correct' if result['is_correct'] else 'wrong'
        label = {'failed': '请求失败', 'correct': '答对', 'wrong': '答错'}[status]
        rows.append(f'''<tr data-category="{safe(result.get('category', '未分类'))}" data-status="{status}">
<td>{safe(result['id'])}<br><span class="muted">{safe(result.get('category'))}</span></td>
<td><details><summary>展开题目</summary>{safe(result['question'])}</details></td>
<td>{safe(result.get('raw_answer') if result.get('raw_answer') is not None else result.get('model_answer'))}</td>
<td>{safe(result['expected_answer'])}</td><td><span class="tag {status}">{label}</span></td>
<td>{safe(result.get('normalized_correct'))}</td><td>{safe(result.get('format_valid'))}</td>
<td>{safe(result.get('latency_ms'))}</td><td>{safe(result.get('error_type')) if failed else '无'}</td></tr>''')
    options = ''.join(f'<option value="{safe(c)}">{safe(c)}</option>' for c in sorted({r.get('category', '未分类') for r in report['results']}))
    telemetry = report.get('telemetry', {})
    mock = report.get('run_type') == 'mock'
    cards = ''.join(f'<div class="card"><span>{safe(label)}</span><strong>{safe(value)}</strong></div>' for label, value in [
        ('严格准确率', percentage(report.get('accuracy'))),
        ('规范化准确率', percentage(report.get('normalized_accuracy'))),
        ('输出格式合规率', percentage(report.get('format_valid_rate'))),
        ('请求失败', report.get('failed_count')),
    ])
    config = {key: report.get(key) for key in ('run_id', 'model', 'prompt_version', 'dataset_split', 'dataset_sha256', 'request_config')}
    config['telemetry'] = telemetry
    html = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>LLM-Logic-Tester 评测报告</title><style>
*{box-sizing:border-box}body{margin:0;background:#f4f6fb;color:#1c2940;font:15px/1.6 system-ui,"Microsoft YaHei",sans-serif}main{max-width:1440px;margin:auto;padding:40px 24px}h1{font-size:30px;margin:4px 0}h2{font-size:20px}.muted{color:#63718b;font-size:13px}.banner{border-left:4px solid #4662d9;padding:12px 18px;background:#e8edff;border-radius:8px;margin:20px 0}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:16px;margin:24px 0}.card{background:white;border:1px solid #dde3ee;border-radius:14px;padding:20px}.card span{display:block;color:#63718b}.card strong{font-size:28px;display:block;margin-top:8px}.controls{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}input,select{padding:10px;border:1px solid #cbd3e2;border-radius:8px;background:white;font:inherit}input{min-width:260px;flex:1}.table{overflow:auto;background:white;border:1px solid #dde3ee;border-radius:12px}table{border-collapse:collapse;width:100%;min-width:1050px}th,td{padding:14px;text-align:left;border-bottom:1px solid #e8edf4;vertical-align:top}th{background:#eef1f8;white-space:nowrap}td:nth-child(2){min-width:220px;max-width:400px}td:nth-child(3){max-width:250px;overflow-wrap:anywhere}summary{cursor:pointer;color:#3552c8}.tag{display:inline-block;padding:2px 8px;border-radius:6px;white-space:nowrap}.correct{background:#e0f4e9;color:#176a43}.wrong{background:#fff0df;color:#955614}.failed{background:#ffe4e5;color:#a43141}pre{white-space:pre-wrap;overflow-wrap:anywhere;padding:18px;background:white;border:1px solid #dde3ee;border-radius:12px}footer{margin-top:24px;color:#63718b}
</style><main><div class="muted">LLM-LOGIC-TESTER / EVALUATION</div><h1>逻辑推理评测报告</h1>'''
    html += f'<p class="muted">题集：{safe(report.get("dataset_split"))} · 运行编号：{safe(report.get("run_id"))}</p>'
    banner = ('模拟演示：答案来自题库，不能解释为模型成绩。' if mock else
              '历史真实API报告；辅助指标为离线补算，本次未调用模型。' if report.get('report_variant') == 'offline_rescored' else
              '真实API报告。单次、小样本结果应结合题集范围解释。')
    html += '<div class="banner">' + banner + '</div>'
    html += f'<section class="cards">{cards}</section>'
    html += '<p class="muted">严格匹配仍是主要成绩。规范化仅统一Unicode宽度、首尾空白及句末标点；不抽取解释中的答案。格式合规率只统计已检查的成功回答。历史未记录指标显示“未记录”，不补造耗时或Token用量。</p>'
    html += f'<h2>逐题结果</h2><div class="controls"><input id="search" placeholder="搜索编号、回答或题目"><select id="category"><option value="">全部类别</option>{options}</select><select id="status"><option value="">全部结果</option><option value="correct">答对</option><option value="wrong">答错</option><option value="failed">请求失败</option></select></div><p id="count" class="muted"></p>'
    html += '<div class="table"><table><thead><tr><th>题目</th><th>内容</th><th>模型回答</th><th>标准答案</th><th>严格结果</th><th>规范化正确</th><th>格式合规</th><th>耗时ms</th><th>错误类型</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>'
    html += '<h2>实验配置与可用遥测</h2><pre>' + safe(json.dumps(config, ensure_ascii=False, indent=2)) + '</pre>'
    html += '''<footer>生成于本地，无外部脚本或资源。条件结构化核验不等同于对模型内部推理过程的验证。</footer></main>
<script>const rows=[...document.querySelectorAll('tbody tr')];function update(){const q=document.getElementById('search').value.toLowerCase();const c=document.getElementById('category').value;const s=document.getElementById('status').value;let n=0;for(const r of rows){const visible=(!c||r.dataset.category===c)&&(!s||r.dataset.status===s)&&r.textContent.toLowerCase().includes(q);r.hidden=!visible;if(visible)n++;}document.getElementById('count').textContent='显示 '+n+' / '+rows.length+' 条记录';}for(const id of ['search','category','status'])document.getElementById(id).addEventListener('input',update);update();</script></html>'''
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding='utf-8')
    return output_path


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='将JSON评测报告转换为可筛选的HTML')
    parser.add_argument('report', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding='utf-8-sig'))
    print(render_report(report, args.output or args.report.with_suffix('.html')))
