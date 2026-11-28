# 参考设计与实现范围

本轮查阅了以下官方GitHub仓库及文档。采用的是设计思路，本项目新增实现自行编写；未复制第三方源代码，也未把这些框架作为运行依赖或宣称与其评分兼容。

| 参考项目 | 已阅读的官方文档 | 本项目采用的思路 | 本地实现 |
|---|---|---|---|
| EleutherAI/lm-evaluation-harness | [任务配置与过滤器](https://github.com/EleutherAI/lm-evaluation-harness/blob/main/docs/task_guide.md) | 将答案处理与指标分开，公开规则 | scoring.py；严格匹配与规范化匹配分别统计 |
| promptfoo/promptfoo | [输出断言与指标](https://github.com/promptfoo/promptfoo/blob/main/site/docs/configuration/expected-outputs/index.md) | 分别检查输出约束与内容正确性 | format_valid独立字段；本地可筛选HTML报告是结合本项目需求自行设计 |
| modelscope/evalscope | [自定义模型接口](https://github.com/modelscope/evalscope/blob/main/docs/en/advanced_guides/custom_model.md) | 独立模型适配层与统一输出对象 | model_client.py、evaluation_types.py；另为本项目增加耗时和Token遥测 |

文档读取日期：2026-11-28。所读取文档的GitHub blob SHA分别为 `61172788f96865300020c3ed3269627fc8a60191`、`5b3fb530f102a89e70a17d8472359b7f70529702`、`c6427c8caa32c36f29dddd8781e3920806d7095e`，这是文档文件的标识，不是本项目或上游仓库的提交号。

## 评分规则

1. 严格成绩沿用历史规则：裁剪回答首尾空白后，与标准答案完全相等。
2. 辅助规范化成绩：Unicode NFKC、首尾空白及句末的句号、问号、感叹号处理，然后比较；不从解释中抽取人名，不作子串匹配，不删除否定词。
3. 格式合规：回答必须是完整的某个对象名称，或“无法确定”“条件矛盾”。这是本项目逻辑题的专用约束，不是通用JSON Schema验证器。格式合法仍可能答错。
4. 请求失败不作为可评分的模型回答；继续分别统计失败数和成功请求内准确率。规范化指标不会覆盖严格成绩。

例如“小周。”可在辅助规范化规则下匹配“小周”，但严格成绩仍为错误、格式也不合规。“不是小周”“答案是小周”不会因包含“小周”而得分。

## 遥测与历史记录

`ModelReply`保存内容、服务端返回的模型名称和可用Token统计。返回名称可能仍是别名，不代表已获得固定模型版本。当前适配器仍按DeepSeek现有调用参数实现；未宣称其他供应商已验证可用。耗时为客户端单次调用及本地答案处理耗时，不是首Token延迟，也不包括落盘耗时。

Token字段只累计实际返回的值，单独记录覆盖请求数；未知值显示未记录。没有价格计算。历史报告不会补造耗时、用量或服务端模型名。

`rescore_report.py`会先验证题库SHA-256及严格成绩一致性，把辅助指标保存为独立派生报告；原始报告不覆盖。旧报告未保存原始文本时只能使用其model_answer，无法恢复先前裁剪的空白。

## 本轮验证

41项离线测试覆盖原有断点续跑、题库核验、变体一致性，以及新的规范化边界、否定句、输出格式、适配器响应解析、缺失遥测、HTML转义和历史离线补算。真实历史报告的主成绩不变。本轮未新增付费模型请求，新增SDK解析首先通过替身响应验证；后续推理模式对照已记录真实遥测，见experiments/thinking_control_protocol_20261128.md。

## 使用

```bash
python main.py --check-only
python main.py --demo --html-report
python render_report.py experiments/test_v2_20261128.json --output reports/history.html
python rescore_report.py experiments/test_v2_20261128.json --dataset datasets/test.json --output reports/test_v2_enriched.json
python render_report.py reports/test_v2_enriched.json --output reports/test_v2_enriched.html
python -m unittest discover -v
```

去掉`--demo`且不使用`--check-only`时会发起真实API请求。评分改动只作用于新增或显式派生报告，不改写已冻结的原始实验报告。
