import argparse
from html import escape
import json
from pathlib import Path
from extraction_guard import VERSION, guarded_solve

ISSUE_LABELS = {
    'UnsupportedSource': '题面不符合支持的语法，请人工解析',
    'InvalidModelJSON': '模型输出不是合法的标准JSON',
    'InvalidModelObject': '模型JSON顶层不是对象',
    'InvalidModelObjects': '对象列表格式有误或名称重复',
    'InvalidModelRelations': '关系列表格式有误或引用未声明对象',
    'UnknownOrIncompatibleDirection': '排序方向未知或与题目场景不一致',
    'ObjectCoverageMismatch': '模型对象列表与题面不一致',
    'DirectRelationMismatch': '直接关系有遗漏、增加或方向错误',
    'OriginalRequestFailed': '原请求失败，没有可校验的回答',
}


def replay(report):
    cases = []
    for record in report['results']:
        if record.get('prompt_arm') != 'off_structured_json':
            continue
        if record['status'] == 'success':
            result = guarded_solve(record.get('raw_answer'), record['question'])
        else:
            result = dict(status='needs_review', answer=None,
                          audit=dict(issues=[{'code': 'OriginalRequestFailed'}], missing_objects=[], extra_objects=[],
                                     missing_relations=[], extra_relations=[]))
        # 预期答案仅用于评测已产生的输出，不用于校验、路由或求解。
        result.update(id=record['parent_id'], question=record['question'], original_model_answer=record.get('model_answer'),
                      expected_answer=record['expected_answer'])
        result['original_is_correct'] = record['status'] == 'success' and record.get('model_answer') == record['expected_answer']
        result['is_correct'] = result['status'] == 'answered' and result['answer'] == record['expected_answer']
        cases.append(result)
    answered = [r for r in cases if r['status'] == 'answered']
    correct = sum(r['is_correct'] for r in answered)
    return dict(guard_version=VERSION, source_run_id=report['run_id'], run_type='offline_guarded_replay', total=len(cases),
                original_model_correct=sum(r['original_is_correct'] for r in cases),
                answered=len(answered), needs_review=len(cases)-len(answered), correct=correct,
                coverage=len(answered)/len(cases) if cases else None,
                correct_over_all=correct/len(cases) if cases else None,
                accuracy_on_answered=correct/len(answered) if answered else None, cases=cases,
                limitation='仅固定题式的离线开发回放；解析所有题面条件后检查模型关系覆盖。人工复核题不计答对。只覆盖本项目声明、比较句与查询语法，不是通用文本理解或模型提取准确率提升。')


def render_audit(result, output):
    def safe(value):
        return escape('—' if value is None else str(value),quote=True)
    rows=[]
    for case in result['cases']:
        audit=case['audit']
        diagnostics={key:audit.get(key) for key in ('issues','missing_objects','extra_objects','missing_relations','extra_relations')}
        source = audit.get('source') or {}
        evidence = dict(order_basis=source.get('order_basis'), query=source.get('query'),
                        source_conditions=source.get('evidence'), normalized_model=audit.get('model'))
        labels = '；'.join(ISSUE_LABELS.get(issue['code'], issue['code']) for issue in audit['issues']) or '全部直接条件通过检查'
        rows.append(f'''<tr data-status="{case['status']}"><td>{safe(case['id'])}</td>
<td>{'已返回答案' if case['status']=='answered' else '待人工复核'}</td><td>{safe(case['answer'])}</td>
<td>{safe(case['expected_answer'])}</td><td>{safe(labels)}<details><summary>查看缺失或多出的关系</summary><pre>{safe(json.dumps(diagnostics,ensure_ascii=False,indent=2))}</pre></details>
<details><summary>逐条条件与模型提取结果</summary><pre>{safe(json.dumps(evidence,ensure_ascii=False,indent=2))}</pre></details>
<details><summary>查看题面</summary>{safe(case['question'])}</details></td></tr>''')
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>关系提取与输入校验</title>
<style>*{box-sizing:border-box}body{background:#f4f6fb;color:#1b2940;font:15px/1.7 system-ui,"Microsoft YaHei",sans-serif;margin:0}main{max-width:1200px;margin:auto;padding:36px 24px}h1{font-size:30px}.cards{display:flex;gap:16px;flex-wrap:wrap;margin:24px 0}.card{flex:1;min-width:190px;padding:20px;border:1px solid #dbe2ee;border-radius:12px;background:white}.card strong{display:block;font-size:32px}.banner{padding:16px;background:#e9edff;border-left:4px solid #5066c9}.scroll{overflow:auto;border-radius:10px;border:1px solid #dbe2ee}table{background:white;width:100%;border-collapse:collapse}td,th{padding:14px;text-align:left;vertical-align:top;border-bottom:1px solid #e1e7f0}th{background:#edf1f8}pre{white-space:pre-wrap;overflow-wrap:anywhere}select{padding:9px;border:1px solid #cad3e2;border-radius:8px;margin:16px 0}footer{margin-top:24px;color:#63718b}summary{cursor:pointer;color:#3654b8}</style>
<main><div>LLM-LOGIC-TESTER / INPUT AUDIT</div><h1>先检查关系，再交给程序求解</h1><div class="banner">复用已保存的模型输出，未调用模型。只有对象和全部直接条件通过固定题式检查时才求解；其他情况明确进入待复核。</div>'''
    page+=f'''<div class="cards"><section class="card">返回答案 / 全部题目<strong>{result['answered']} / {result['total']}</strong></section>
<section class="card">待复核<strong>{result['needs_review']}</strong></section>
<section class="card">答对 / 全部题目<strong>{result['correct']} / {result['total']}</strong></section></div>'''
    page+=f"<p>原模型最终字段答对 {result['original_model_correct']} / {result['total']}。上方结果为固定题式校验后交给程序求解的离线回放。</p>"
    page+='<p>不要把已回答子集的正确率当作整体准确率；待复核题未计为答对。标准答案只在求解结束后用于评测。</p><select id="status"><option value="">全部记录</option><option value="needs_review">待复核</option><option value="answered">已回答</option></select><div class="scroll"><table><thead><tr><th>题目</th><th>处理状态</th><th>返回答案</th><th>评测答案</th><th>诊断</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'
    page+='<footer>'+safe(result['limitation'])+'</footer></main><script>document.getElementById("status").addEventListener("change",function(){for(const row of document.querySelectorAll("tbody tr")){row.hidden=!!this.value&&row.dataset.status!==this.value;}});</script></html>'
    output=Path(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(page,encoding='utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='不使用答案进行关系覆盖校验，离线回放已保存输出')
    parser.add_argument('report',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--html',type=Path)
    args=parser.parse_args()
    result=replay(json.loads(args.report.read_text(encoding='utf-8')))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if args.html: render_audit(result,args.html)
    print('题数：',result['total'],'；返回答案：',result['answered'],'；待复核：',result['needs_review'])
    print('答对/全部题目：',result['correct'],'/',result['total'])
    for case in result['cases']:
        print(case['id'],case['status'],'答案：',case['answer'],'问题：',[issue['code'] for issue in case['audit']['issues']])
    print(result['limitation'])
