# 提示词能否接近原生推理：预先固定的三组对照

## 三种配置

| 组别 | 推理开关 | 输出要求 |
|---|---|---|
| off_direct_json | 关闭 | 仅final_answer字段 |
| off_structured_json | 关闭 | 先输出排序方向、对象、直接关系、候选答案，再输出final_answer |
| on_direct_json | 开启 | 与第一组完全相同的提示词，仅final_answer字段 |

使用3道已知困难题及原题/两个顺序变体，各版本重复3次，每组27次，共81次；种子2026112804随机交错。三组统一max_tokens=4096、timeout=60、max_retries=0，调用deepseek-flash。温度、top_p、reasoning_effort不显式设置，沿用服务端默认。种子只控制请求顺序，不控制模型采样。

关闭直接JSON组与开启直接JSON组提示词完全相同，仅推理开关不同。关闭结构化组改变了输出结构与提示词长度，是一个整体的结构化作答方法，不宣称只改变“思考程度”。完整文本在prompting_protocol.py中固定，并保存到报告prompt_templates。

## 统一评分

只使用严格JSON解析后的final_answer字符串，对三组执行相同的裁剪首尾空白后完全匹配评分。不能从解释或Markdown中搜索答案，也不修复坏JSON；重复JSON键、NaN、非对象或无效最终字段均不接受。最终字段正确性与格式合规单独报告：例如最终字段正确但缺少结构化必需字段，最终答案可得分、格式仍不合规。

格式无效是模型输出问题，不冒充网络请求失败。空响应或截断沿用评测器的失败分类。请求失败、无效JSON、SchemaMismatch与答案错误分别可追溯。中间结构与题库人工结构化条件进行核验，但不把求解器答案替换为模型答案。

辅助结构核验检查对象、排序方向、直接约束多重集合与候选答案集合是否正确。模型提取的结构不用于覆盖final_answer评分，因此这仍是纯模型作答对比，不是程序替模型求解后的混合成绩。

## 解释边界

这批题已多次查看，是开发用途的困难案例，不再是未见留出题。每组27次不是27道独立任务。评分格式改为统一JSON最终字段，不能把新成绩直接与过去整段纯文本严格匹配成绩当作同协议提升。先固定方案再请求，实验后不改提示词、不因错误重试。效果若好，只能说明该结构化方法在本轮的效果，需要新题验证泛化。

## 复现

```bash
python build_prompting_control.py
python main.py --split prompting --thinking per-trial --max-tokens 4096 --check-only
python main.py --split prompting --thinking per-trial --max-tokens 4096 --html-report
python analyze_prompting_control.py experiments/prompting_v1_20261128.json --output reports/prompting_analysis.json
```

第三条命令会产生81次真实API请求。默认不启用服务端JSON强制模式；三组都靠提示词约束JSON，以便观察格式遵循。仅发送题目和该组提示词，标准答案、类别、核验条件不会发给模型。
