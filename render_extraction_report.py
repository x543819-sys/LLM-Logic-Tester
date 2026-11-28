"""可筛选的只提取流程报告；API失败、待复核和程序答错分开显示。"""
from html import escape
import json
from pathlib import Path

from extraction_protocol import summarize_extraction

LABELS = {'format_valid': 'JSON格式', 'objects_valid': '对象覆盖', 'relations_valid': '直接关系',
          'evidence_valid': '原文证据', 'query_valid': '查询'}
ISSUES = {'InvalidExtractionJSON': 'JSON解析失败', 'InvalidExtractionSchema': '输出结构不符合协议',
          'EvidenceMismatch': '引用、条件编号或引用与关系的对应有误', 'QueryMismatch': '查询提取与原题不一致',
          'UnsupportedSource': '题面不在支持语法内', 'ObjectCoverageMismatch': '对象遗漏或增加',
          'DirectRelationMismatch': '关系缺失、增加或方向错误',
          'UnknownOrIncompatibleDirection': '排序方向无法确认'}


def render_extraction_report(report, output):
    stats = summarize_extraction(report)
    def safe(value):
        return escape('—' if value is None else str(value), quote=True)
    def pretty(value):
        return safe(json.dumps(value, ensure_ascii=False, indent=2))
    rows = []
    for record in report['results']:
        extraction = record.get('extraction') or {}
        status = extraction.get('status', 'request_failed')
        label = {'answered': '程序已回答', 'needs_review': '待人工复核', 'request_failed': '请求失败'}[status]
        checks = ''.join(f"<td>{'通过' if extraction.get(k) is True else '未通过' if extraction.get(k) is False else '未检查'}</td>" for k in LABELS)
        codes = [issue['code'] for issue in extraction.get('issues', [])]
        reason = '；'.join(ISSUES.get(code, code) for code in codes) or record.get('error_type') or '检查通过'
        evidence = dict(issues=extraction.get('issues'), extracted_query=extraction.get('extracted_query'),
                        audit=extraction.get('audit'))
        correct = '答对' if record.get('is_correct') is True else '答错' if status == 'answered' else '未自动作答'
        rows.append(f'''<tr data-status="{safe(status)}"><td>{safe(record['id'])}<small>{safe(record['category'])}</small></td>
<td>{label}</td>{checks}<td>{safe(record.get('model_answer'))}<small>{correct}</small></td>
<td>{safe(record['expected_answer'])}</td><td>{safe(reason)}
<details><summary>题目与原始提取</summary><p>{safe(record['question'])}</p><pre>{safe(record.get('raw_answer'))}</pre></details>
<details><summary>条件检查依据</summary><pre>{pretty(evidence)}</pre></details></td></tr>''')
    mocked = report['run_type'] == 'mock'
    banner = ('固定模拟输出演示 · 无模型调用 · 所有通过/失败均为人为设计，不能当作模型成绩' if mocked
              else '真实API运行 · 程序答案来自通过检查的模型关系与模型查询；标准答案只在事后评分使用')
    cards = [('题目总数', stats['total']), ('自动回答', stats['answered']), ('待复核', stats['needs_review']),
             ('请求失败', stats['request_failed']), ('答对 / 全部', f"{stats['correct']} / {stats['total']}")]
    card_html = ''.join(f'<section><span>{safe(title)}</span><strong>{safe(value)}</strong></section>' for title, value in cards)
    check_html = ''.join(f"<li>{safe(LABELS[key])}：通过 {value['passed']} / 成功请求 {value['successful_requests']}；实际可检查 {value['checked']}</li>" for key, value in stats['checks'].items())
    page = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>LLM只提取条件：检查与求解</title><style>
*{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#1b2c42;font:15px/1.65 system-ui,"Microsoft YaHei",sans-serif}main{max-width:1500px;margin:auto;padding:32px 24px}h1{font-size:29px}header p{color:#526278}.banner{padding:16px;border-left:4px solid #4c63bc;background:#e8edfc}.cards{display:flex;gap:12px;flex-wrap:wrap;margin:24px 0}.cards section{flex:1;min-width:150px;padding:20px;background:white;border:1px solid #d8e0ed;border-radius:12px}.cards span,.cards strong{display:block}.cards strong{font-size:29px}.flow{padding:16px;background:white;border:1px solid #d8e0ed;border-radius:10px}select{margin:18px 0;padding:10px;border:1px solid #c8d4e6;border-radius:7px}.scroll{overflow:auto;background:white;border:1px solid #d8e0ed;border-radius:10px}table{border-collapse:collapse;width:100%;min-width:1100px}td,th{padding:12px;text-align:left;vertical-align:top;border-bottom:1px solid #e1e7f0}th{background:#edf1f8;white-space:nowrap}small{display:block;color:#68758b}pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:500px;overflow:auto}details{min-width:220px;max-width:600px}summary{cursor:pointer;color:#3859aa}footer{color:#64728a;margin-top:22px}
</style><main><header><p>LLM-LOGIC-TESTER / EXTRACTION ONLY</p><h1>模型提取条件，程序检查后求解</h1></header>'''
    page += f'<div class="banner">{safe(banner)}</div><div class="cards">{card_html}</div>'
    page += '<div class="flow">题目 → 模型提取对象、关系、查询与原文 → 完整性检查 → 通过：Python求解 / 未通过：待复核</div>'
    page += '<p>待复核、请求失败和待处理题均未计为答对。覆盖率使用全部题目作分母；检查统计使用成功请求作分母，未检查项保留未知。</p>'
    page += f"<p>自动回答覆盖率 {stats['answered']}/{stats['total']}；自动回答中的错误 {stats['wrong_answered']}；待处理 {stats['pending']}。</p><ul>{check_html}</ul>"
    page += '<label>筛选处理状态：<select id="status"><option value="">全部记录</option><option value="needs_review">待人工复核</option><option value="answered">程序已回答</option><option value="request_failed">请求失败</option></select></label>'
    page += '<div class="scroll"><table><thead><tr><th>题目</th><th>处理状态</th>' + ''.join(f'<th>{safe(label)}</th>' for label in LABELS.values()) + '<th>程序答案</th><th>评测答案</th><th>诊断与证据</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>'
    page += '<footer>当前语义检查只支持明确限定的题式；不支持的表达进入待复核。固定题式也可以直接由程序求解，本报告用于审计模型提取，不证明大模型的必要性或新提示词的真实效果。客户端耗时含本地检查与求解；模拟耗时不代表模型延迟。</footer></main>'
    page += '<script>document.getElementById("status").addEventListener("change",function(){for(const row of document.querySelectorAll("tbody tr")){row.hidden=!!this.value&&row.dataset.status!==this.value;}});</script></html>'
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding='utf-8')
    return path
