# 推理模式对照：预先固定的方案

## 设计

- 使用已有27次重复对照计划中的相同题面、v2提示词和标准答案。将每条计划复制为thinking=disabled和thinking=enabled两组，各27次，共54次。
- 两组统一max_tokens=4096、timeout=60、max_retries=0、同一请求模型名称deepseek-flash。旧的256额度报告保留为历史，不作为直接对照组。
- 唯一改变的显式生成参数为thinking开关。均不设置temperature、top_p、reasoning_effort，沿用服务端默认行为；推理模式的默认高努力属于服务端模式行为。
- 使用种子2026112803打乱全部54次请求，随机交错两个模式。此种子控制执行顺序，不是模型采样种子。
- 仅将响应content作为最终答案评分；不将reasoning_content当作答案，也不保存其具体内容。记录是否观察到非空推理字段、可用reasoning_tokens、结束原因与服务端指纹。
- 截断记录为TruncatedAnswer，不算可评分的正确答案，保留返回用量。统一额度不保证所有请求都不会截断。任何失败不自动重试。
- 逐题保存；若中断，只续跑未保存请求。模型请求与评分规则不因结果修改。

## 分析

分别报告两组正确/27、请求失败与截断、可用耗时与Token统计、相同题面内回答变化。按paired_trial_id对齐两组，描述两组均正确、仅开启正确、仅关闭正确和均错误的次数；它们对应相同题目的不同调用，不共享随机采样种子。

样本来自此前事后选出的3道困难题，每题3种条件顺序、各3次重复，不能将27次当作27道独立任务。仅作该配置下的描述性比较，不推断整个模型能力，不宣称因果显著性。

## 接口依据

2026-11-28查阅[DeepSeek推理模式文档](https://api-docs.deepseek.com/guides/thinking_mode/)和[Chat Completions参数](https://api-docs.deepseek.com/api/create-chat-completion/)。开关通过extra_body传入；reasoning_content与content分开；用量可包含completion_tokens_details.reasoning_tokens。max_tokens统一设置避免将不同额度混入模式对照。

## 复现

```bash
python build_thinking_control.py
python main.py --split thinking --thinking per-trial --max-tokens 4096 --check-only
python main.py --split thinking --thinking per-trial --max-tokens 4096 --html-report
python analyze_thinking_control.py experiments/thinking_v2_20261128.json --output reports/thinking_analysis.json
```

第三条命令产生54次真实API请求。中断后保留所有参数并添加--resume-report继续；已保存请求不重发。
