# LLM-Logic-Tester

基于Python与大模型API的中文逻辑推理自动化评测项目，目前以顺序关系题为主。

## 已实现功能

- 从JSON题库读取题目和标准答案。
- 检查重复题目编号。
- 调用DeepSeek API批量答题。
- 统计总体准确率及各类别准确率。
- 保存带时间、模型名称和提示词的JSON报告。
- 展示错题并进行人工错误分析。
- 对配置了结构化条件的题目，枚举合法顺序以核验标准答案。
- 支持仅检查题库、不调用模型的运行模式。
- 对限定中文题式逐条解析条件，检查模型提取的对象和关系；未通过时转为待复核。
- 新增只提取配置：模型输出对象、直接关系、查询及原文证据，通过检查后由Python求解。

## 当前实验记录

在8道开发题上，两次运行的总体准确率均为87.50%：

| 提示词配置 | 正确题数 | 总题数 | 准确率 |
|---|---:|---:|---:|
| 原始提示词 | 7 | 8 | 87.50% |
| v2提示词 | 7 | 8 | 87.50% |

两次均在同一道唯一答案题上回答“无法确定”，该题标准答案已通过人工分析和排列枚举核验。

这些题目用于开发与提示词调整。样本量较小，上述结果不代表模型的整体推理能力，也不能证明两种提示词效果相同。

## 运行环境

- Python 3.12
- 依赖见 `requirements.txt`
- 真实模型评测需要DeepSeek API密钥及可用额度

安装依赖：

```bash
python -m pip install -r requirements.txt
```

仅检查题库：

```bash
python main.py --check-only
```

运行排列核验示例：

```bash
python verify_order.py
```

运行真实模型评测前，在运行环境中设置 `DEEPSEEK_API_KEY`，然后执行：

```bash
python main.py
```

真实评测会产生API调用费用。密钥不应写入源代码或提交到Git。

## 主要文件

- `main.py`：批量模型评测与报告生成。
- `questions.json`：8道开发题、标准答案、类别和结构化条件。
- `verify_order.py`：排列枚举核验函数与三类示例检查。
- `check_dataset.py`：题目编号与已配置标准答案的核验。
- `analyze_report.py`：读取历史报告，离线统计类别表现。
- `try_model.py`：单题API调用测试。
- `reports/error_analysis.md`：人工错误分析记录。

## 当前限制

- 使用最终答案匹配评分，不评判模型内部推理过程。
- 通用中文题目仍需人工配置结构化条件；新增自动解析仅支持本项目明确限定的声明、比较句与查询语法。
- 当前8道开发题和12道合成留出题均配置结构化核验；中文与结构化条件的对应仍需人工审阅。
- 枚举方法适用于少量对象，人数增加后计算量快速增长。
- 已完成同一请求模型的顺序扰动、重复调用、推理开关及提示词对照；尚未完成多模型对比，样本仍较小。

## 开发方式

本项目在AI辅助下逐步编写，通过本地运行、人工核题和错误分析验证功能。

## 逐题保存与失败处理

每道题完成后立即追加JSONL记录，并更新JSON报告。请求失败使用 `status: failed`、`is_correct: null` 标记；模型答错则是 `status: success`、`is_correct: false`。鉴权或权限错误会停止后续请求，其他API请求错误会记录后继续，不自动重试。

报告分别显示请求成功、请求失败、尚未处理的题数，以及全题集准确率（正确/全部题目）和成功请求内准确率（正确/请求成功题目）。无成功请求时，后一个指标为null。仅成功返回的错误答案进入错题列表。

无需密钥的模拟演示（故意让第二题请求失败，其余答案取自题库）：

```bash
python main.py --demo
```

模拟结果标记为 `run_type: mock`，不能用作模型能力成绩。历史真实评测成绩仍保留原记录。

离线回归检查：

```bash
python -m unittest -v test_eval_runner
python main.py --check-only
```

可用 `--prompt-version v1` 或 `--prompt-version v2` 选择提示词，用 `--report-dir` 指定输出目录。报告记录题库文件SHA-256以区分不同版本。支持通过 `--resume-report` 显式断点续跑：验证配置后，以逐题记录为准恢复，仅处理剩余题目。文件替换遇到短暂权限错误会有限次重试，不重发模型请求。


## 开发题与合成留出题

`questions.json` 保留原8道开发题的题面、答案和编号，补齐结构化条件。`datasets/test.json` 是单独设计的12道合成留出题，分为顺序推理、条件不足和条件矛盾，每类4题。提示词v1/v2未因新题修改。

这是一套小规模、同一任务家族的合成题，模板与开发题存在相似性，并非公开标准基准，也没有进行严格语义去重。题面由结构化条件生成，答案先人工指定，再用枚举器核验。留出题首次真实评测前未用于调参；仅做离线核验和模拟不构成模型成绩。首次真实结果见下文。若以后根据其错误修改提示词，这套题也应转为开发用途，另建新的留出题。

```bash
python main.py --split dev --check-only
python main.py --split test --check-only
python main.py --split test --demo
```

去掉 `--check-only` 或 `--demo` 会发起真实模型请求并按平台规则计费。报告记录实际split及题库SHA-256。只有题目文本会被发给模型，标准答案、核验条件和类别保留在本地。核验器既支持查询某个位置，也支持查询指定两人中谁靠前；完整顺序不唯一时，所问答案仍可能唯一。若有矛盾条件，即使所问局部关系可比较，也按全局条件矛盾处理。

枚举器限制最多8个对象，避免意外的大规模阶乘计算。全部离线回归测试：

```bash
python -m unittest discover -v
```


## v2首次合成留出题真实评测（2026-11-28）

使用固定v2提示词，请求模型名称 `deepseek-flash`，共12次请求，全部成功，无请求失败。原始报告：[experiments/test_v2_20261128.json](experiments/test_v2_20261128.json)。

| 类别 | 正确/总题数 | 准确率 |
|---|---:|---:|
| 顺序推理 | 1/4 | 25.00% |
| 条件不足 | 4/4 | 100.00% |
| 条件矛盾 | 4/4 | 100.00% |
| 总体 | 9/12 | 75.00% |

错误题为test_001、test_002、test_004，标准答案均再次通过枚举核验。具体依据见 [错误分析](reports/error_analysis.md)。提示词与标准答案未因该结果修改。本次为一次小样本观察，各类仅4题；不能推断整体模型能力或内部原因，也不能与不同题集上的开发成绩87.50%直接解释为性能下降。


## 条件顺序扰动实验

固定v2提示词，将12道原题的条件重新排列，生成23个互不重复的非原始变体。23次请求全部成功，19题正确（82.61%）。12个题组中3组出现回答变化，9组原题与全部变体都正确。

这不是性能提升结论：每个版本仅调用一次、没有原题重复调用对照，不能排除采样及服务端波动；变体也不是独立任务样本。设计、结果、断点恢复记录及复现命令见 [实验说明](experiments/order_protocol_20261128.md)。

新增 `build_order_variants.py` 生成固定种子的变体，`analyze_order_robustness.py` 对齐原题与变体报告。报告和分析保存在 `experiments/`，普通临时运行报告仍位于被Git忽略的 `reports/`。


## 参考开源设计后的评测层完善

参考 [lm-evaluation-harness](https://github.com/EleutherAI/lm-evaluation-harness)、[promptfoo](https://github.com/promptfoo/promptfoo) 和 [EvalScope](https://github.com/modelscope/evalscope) 的官方文档，新增了独立评分模块、专用输出格式检查、模型适配层和可筛选的本地HTML报告。参考内容、实现范围和评分边界见 [参考设计说明](docs/REFERENCE_DESIGN.md)。本项目未引入这三个框架作为依赖。

- 严格匹配仍为主成绩，辅助规范化成绩单独呈现，不用宽松规则覆盖旧成绩。
- 区分格式不合规、合法但错误的答案、请求失败。
- 新请求可记录服务端返回模型名、客户端耗时和可用Token字段；历史缺失值保持未知。
- HTML支持类别、结果和关键词筛选，展开逐题内容。模拟报告会明确标注；历史离线补算不等于新模型评测。

```bash
python main.py --demo --html-report
python render_report.py experiments/test_v2_20261128.json --output reports/history.html
```

本轮41项离线测试通过，未新增真实模型调用，底层模型参数未改变，历史严格成绩也未改变。


## 27次随机交错重复对照

针对此前回答变化的test_001、test_002、test_004，分别用原题和两个条件顺序变体各调用3次，固定v2提示词及调用参数，用种子2026112802打乱27次请求。

- 全部27次请求成功，严格正确5次。三题是事后挑选的困难案例，不能与完整题集成绩比较。
- 9个固定题面中7个出现重复调用回答变化；同题面不一致比例55.56%，跨顺序61.73%。
- 这些配对非独立，每个版本仅3次。结果说明同题面内也有波动，不能把之前差异都解释为顺序效应。
- 其中1次包含正确最终答案但附带解释，违反输出格式，严格评分保持错误。

[实验协议、恢复经过与结果](experiments/repeat_control_protocol_20261128.md) · [原始报告](experiments/repeat_v2_20261128.json) · [对齐分析](experiments/repeat_analysis_20261128.json)

新增 `build_repeat_control.py` 固定27次交错计划，`analyze_repeat_control.py` 分开统计同题面内和跨顺序的差异。已保存48项自动化测试。文件替换持续失败时可另存新快照，保留原文件及逐题记录。


## 统一额度的推理模式对照

对既有3道困难题，按3种条件顺序、各3次重复，在关闭与开启推理模式下分别调用27次。两组统一max_tokens=4096、同一v2提示词和评分规则，54次请求随机交错。

| 模式 | 严格正确 | 回答变化的固定题面单元 | 平均客户端耗时 |
|---|---:|---:|---:|
| 关闭推理 | 6/27（22.22%） | 7/9 | 0.74秒 |
| 开启推理 | 27/27（100%） | 0/9 | 1.59秒 |

本次54次请求成功、无截断。开启模式返回了可用的推理Token统计。这是3道事后选择的困难题，重复调用不等于独立新题，不能把本次100%推广到整体能力。两个模式均使用4096额度，旧256额度结果仅为历史记录。

[完整协议及限制](experiments/thinking_control_protocol_20261128.md) · [原始报告](experiments/thinking_v2_20261128.json) · [对比分析](experiments/thinking_analysis_20261128.json)

CLI保持原有默认参数，以便复现旧实验。要为逻辑题显式开启推理，可使用：

```bash
python main.py --split test --thinking enabled --max-tokens 4096 --html-report
```

该命令会产生新的真实API请求。对照复现使用`--split thinking --thinking per-trial --max-tokens 4096`（54次请求）。新增`build_thinking_control.py`与`analyze_thinking_control.py`生成和分析对照；`render_thinking_comparison.py`生成分组报告。


## 提示词与原生推理的三组对照

固定三组：关闭推理直接JSON、关闭推理先输出约束结构、开启推理直接JSON。相同3道已知困难题及顺序变体，每组27次，共81次随机交错请求，统一4096输出额度。只对JSON的final_answer字段作同一套严格匹配，格式合规和中间结构单独核验。

本轮出现5次连接错误，未重试，所有记录保留。在三组请求均成功的22个匹配重复单元中：

| 配置 | 最终字段正确 |
|---|---:|
| 关闭推理直接JSON | 9/22（40.91%） |
| 关闭推理结构化JSON | 19/22（86.36%） |
| 开启推理直接JSON | 22/22（100%） |

各组所有成功请求的正确率分别为10/24、23/26、26/26。结构化中间信息核验通过23/26；仍有候选答案算错的情况。结构化提示词在本轮有帮助，但不能据此宣称完全替代原生推理，也不保证更省Token。

[完整协议、缺失处理和多种分母](experiments/prompting_control_protocol_20261128.md) · [原始报告](experiments/prompting_v1_20261128.json) · [分析](experiments/prompting_analysis_20261128.json)

新增prompting_protocol.py固定提示词及最终字段评分，build_prompting_control.py生成计划，analyze_prompting_control.py执行分组与匹配分析，render_prompting_comparison.py生成可筛选页面。此前纯文本成绩不被新规则覆盖。


## 冻结提示词后的新题验证

新增12道此前未用于本项目调参的合成题，每题7个对象；到达先后、高矮、轻重场景各4题，唯一答案、条件不足、条件矛盾各4题。三组提示词不变，每题每组1次，36次请求均成功。

| 配置 | 最终字段正确 |
|---|---:|
| 关闭推理直接JSON | 3/12（25.00%） |
| 关闭推理结构化JSON | 4/12（33.33%） |
| 开启推理直接JSON | 11/12（91.67%） |

结果没有支持将旧题上86.36%的结构化表现直接推广到这批新题。开启组也保留了1个矛盾识别错例。12题、每题一次，仅提供小样本证据。

补充离线回放：把已保存的模型关系交给Python求解，查询仅用题面固定语法解析，正确7/12（原模型最终答案4/12）。没有使用标准答案来求解，也没有追加模型调用；此结果是同数据开发诊断，不能当作通用混合系统或独立测试集成绩。

[方案、首次结果和限制](experiments/fresh_validation_protocol_20261128.md) · [原始报告](experiments/fresh_v1_20261128.json) · [关系诊断](experiments/fresh_structure_diagnostics_20261128.json) · [离线回放](experiments/fresh_hybrid_replay_20261128.json)

新增build_fresh_validation.py、test_fresh_validation.py及replay_hybrid_solver.py。题库生成先固定手工答案、枚举核验，并按约束传递闭包和查询做重命名同构检查；这不保证训练数据去污染或跨任务泛化。

```bash
python main.py --split fresh --thinking per-trial --max-tokens 4096 --check-only
python replay_hybrid_solver.py experiments/fresh_v1_20261128.json --output reports/fresh_hybrid_replay.json
```

上述两条命令均不调用模型。真实复现新题三组实验需去掉--check-only，将产生36次请求。


## 关系覆盖检查与待复核机制

新增 `extraction_guard.py` 和 `audit_model_inputs.py`。对支持的固定题式，程序先解析题面的对象、每一条直接条件、排序方向和查询，再与模型提取结果逐项比较。反向排序声明会统一方向；缺失对象、缺失或多出关系、无法明确解析的语句均进入 `needs_review`，不返回自动答案。关系检查通过后，使用模型的规范化关系进行枚举求解。标准答案与 `verification` 不参与校验或求解。

用既有12题结构化组输出进行离线开发回放，无新增模型请求：

| 处理方式 | 答对/全部题目 | 自动答错 | 待复核 |
|---|---:|---:|---:|
| 原模型最终字段 | 4/12 | 8 | 0 |
| 未加覆盖检查的程序求解 | 7/12 | 5 | 0 |
| 加入覆盖检查的程序求解 | 7/12 | 0 | 5 |

自动回答覆盖率为7/12（58.33%），未提高答对总数。已回答7题全部正确只是这个子集的观察，不能将整体成绩写成100%。这是对已见开发案例的错误拦截，不是独立测试成绩或模型关系提取能力提升。固定题式可以直接交给程序解析求解，因此本功能主要用于审计模型提取过程，不证明必须使用大模型。

```bash
python audit_model_inputs.py experiments/fresh_v1_20261128.json --output reports/input_audit.json --html reports/input_audit.html
python -m unittest -v test_extraction_guard
```

HTML可筛选待复核案例，展开题面条件证据与模型关系差异。矛盾条件是合法任务，检查通过后仍正常求解为“条件矛盾”；不会因存在环而错误地当作输入格式故障。额外的传递关系即使不改变解，也按“只提取直接条件”的约定标为待复核。完整支持范围、边界与结果见 [说明](experiments/extraction_guard_protocol_20261128.md) · [审计记录](experiments/extraction_guard_audit_20261128.json) · [可视报告](experiments/extraction_guard_audit_20261128.html)。


## 只提取条件：新配置与离线演示

`extraction-only-v1` 将模型任务改为提取对象、直接关系、查询与逐条原文，不再输出候选答案或最终答案。例：原文“乙比甲晚到”，在“从早到晚”的方向中提取 `before: 甲, after: 乙`，原文证据仍为“乙比甲晚到”。模型必须同时提取所问位置或比较对象；程序不会在模型提错查询时偷偷替换成题面查询。

新增 `extraction_protocol.py`、`run_extraction.py` 和 `render_extraction_report.py`，复用既有模型适配、逐题保存和断点恢复。通过格式、对象、直接关系、证据对应和查询检查后才求解；未通过转为待复核，API失败独立记录。标准答案及 `verification` 只在本地核题与事后评分使用，不发送给模型、不参与运行时校验/求解。

无需密钥的演示：

```bash
python run_extraction.py --demo --html-report
```

不带参数也默认模拟。6个固定人工fixture中：正常提取与全局矛盾两例可求解；关系遗漏、查询提错、证据不符三例待复核；另有一次模拟请求失败。这些数字是人为设计的功能演示，不能作为模型成绩。HTML可按处理状态筛选，逐项查看检查结果、原始输出和条件证据。

新配置当前没有新增真实模型实验；不能声称相比旧提示词提升了准确率或降低了Token。原有实验报告与成绩保留。原12道fresh题现在用于开发；下一步独立验证需另建未参与修改的新题。

```bash
# 默认检查既有12道开发题；不调用模型
python run_extraction.py --check-only
# 运行所有离线测试
python -m unittest discover -v
```

准备真实评测时，显式使用 `--api`（需要密钥，会产生费用）；默认使用既有12道开发题，`--dataset` 可选择其他符合受限题式的题库。每次API请求只发送固定提取提示词和题目文本，关闭SDK自动重试。

```bash
python run_extraction.py --api --thinking disabled --max-tokens 4096 --html-report
```

报告将自动回答覆盖率、答对/全部、自动回答中的错误、待复核、请求失败分开统计。环节统计中，格式/对象/关系/证据/查询的通过数以成功请求为分母，并另列实际可检查数量；不支持或未检查的项保持未知。客户端耗时包含本地检查和求解，模拟耗时不代表模型延迟。

[新协议、支持边界与复现](experiments/extraction_only_protocol_20261128.md) · [固定模拟报告](experiments/extraction_only_demo_20261128.json) · [演示HTML](experiments/extraction_only_demo_20261128.html)
