# Unified Research CLI：集成后的当前 readiness

## 2026-12-01 全量模式当前状态

统一研究入口的新任务默认 exhaustive，不再按 499/20/100 截断；历史运行仍按原合同恢复。新增持久化论文、窗口和全局比较队列，跨批次绑定 A 的受控审核凭据和真实 Core/L4/发布服务；预算停止与未知发送不重置账本。System B 继续只展示和统计。

本轮通过大范围回归及超过旧限额、跨批次和失败隔离专项验证。707 条槲皮素/HepG2 参考候选已逐条清点，参考集合与自主任务检索严格分开。真实自然语言任务尚待单独新预算，不能把工程测试或参考全文下载当作该任务已完成科研准入/自动发布。来源覆盖、费用估算和具体限制见 [全量模式交付说明](EXHAUSTIVE_RESEARCH_MODE_20261201.md)。以下按日期保留的旧审计为历史记录。


## 2026-11-30 系统 A 机器审核模式

新增显式 `machine-dual-review-v1` 配置与 `machine-reviewed-v1` / `case_stages_v7` 执行路径，连接 A 的受控双路审核、原 Core 门控、审核后的 Context、完整 L4、裁决、待验证假设、幂等结果库与 Atlas 只读快照。默认 V3、V2 候选、开发模式、历史 v5/v6 包和 staging 裁决分别保留。B 的盲审、分数、Gold 与开发备注不参与 A 决策。

当前应分开看待四项状态：工程正向路径已通过隔离测试；V3 与 V2 已有真实供应商响应及原文字节证据；真实选定的两条观察出现审核分歧、保留待审；真实正式 Core/Context、L4、假设及自动发布正向路径本轮未验收。正式发布数量为 0，不能解释为论文之间不存在冲突。

真实验证使用已获取的 PMC4024011 / PMC7749157 有界 Results 窗口，累计 16 次发送，保守账本计费 USD 0.0793944，未知费用为 0；同清单恢复没有增加发送或费用。V2 成功仅为 source-bound candidate，生产合同仍为 `not_activated`。详细实现、测试范围、逐阶段验收与实际产物见 [系统 A 实现与验收报告](SYSTEM_A_MACHINE_IMPLEMENTATION_REPORT_20261130.md)。

下面按日期保留前序工程记录。其中“未配置 verifier”“staging only”等判断继续适用于原开发路径和封存包，不能作为新机器模式的固定返回值；历史“尚未真实调用”的文字描述对应其当时运行。

## 2026-11-30 提取资产接线

统一入口默认 V3 已连接 `extraction_assets` 的原始字节归档、源窗口快照、调用台账、解析候选、字段证据、覆盖与零 API 补提取规划。已验证缓存复用时重跑当前解析器，不重复调用供应商；旧对象缓存明确保留原始字节证据缺口。V3 原文绑定的 Context 候选接入现有字段、标准化视图、合并诊断和 scoped authority 模型，保留 unknown/unresolved。

`configure --enable-joint-extraction-v2-candidate` 另外启用独立预算的 Observation + Context V2 候选请求，默认关闭、默认提取仍为 V3。V2 严格校验窗口引用、逐字证据、本地 ID、组件引用和比较基线；不把 scope 共享条件自动复制到观察，也不转为正式 Core。报告与隔离 Atlas 页面展示这三类资产。V2 生产合同继续 `not_activated`，真实 smoke 尚待单独验证。

V2 适配器明确绑定当前仓库 V2 schema 的 SHA-256，并将其写入请求和候选结果；schema 改变时在发请求前阻断，要求审阅适配器。相关实现与合同进入派生包依赖指纹，避免新代码沿用旧解析结果。

Context 候选不能签发独立科学审核或下游权限；Core 软件准入和 Context 独立审核仍是两道门。完整正式 L4/L5 状态仍为未完成。运行与启用说明见 `docs/ONE_CASE_QUICKSTART.md` 的同日更新。

验证：23 个相关测试文件 **492 passed**；最终合同绑定与字段来源修订后，提取专项分组复测 **20 passed**（17 个合同/资产/权限用例，以及 3 个完整统一入口与恢复用例，包含有效/无效 V2）。默认 V3、V2 候选失败保留 V3、精确字节归档、旧缓存来源缺口和恢复不新增请求均有离线验证。`git diff --check`、Python AST 与审核页 JavaScript 语法检查通过；没有真实模型调用、真实 V2 smoke 或科学权限签发。

## 2026-11-30 前段接口修复

- 真实 BODY 窗口现在生成并传递已有的来源定位上下文，允许既有策略内的 NBSP/SPACE 等价定位；原文、模型引文、坐标与操作审计分别保留。摘要窗口继续精确匹配，不借用 BODY 定位权限。
- Quality 请求构造与结果桥接共用候选去重、定位和泄漏检查，重复候选保留原数组位置，不再产生两端候选集合不一致。
- 已明确绑定供应商、模型和 HTTP 429 的拒绝记录为 `REJECTED`，保留完整费用预留并计入请求次数、重试次数及金额上限。只有这种明确拒绝可以进入既有的有界重试；超时、连接失败、其他状态和未知发送仍阻断自动重发。内部预算 SQLite 增加拒绝证据表，不修改既有请求或配置身份。
- 历史 V5 测试按 `case_stages_v5` 的 17 阶段验证；新自动路径按 `case_stages_v6` 的 20 阶段验证。历史封存包不回写。

验证：在 `.venv-research313` 中运行统一 CLI、B3/B4 科学链、前段修复、Builder/Quality、来源定位、Pilot、缓存依赖、linkage、投影/准入和旧流水线隔离等 20 个选定测试文件，**437 passed**。其中前段修复新增 13 个用例，覆盖真实模块与离线 transport 的重复候选、明确 429 重试、未知发送阻断、来源漂移及预算持久化；未发送真实科研或付费模型请求。该结果是工程回归，不代表正式科学全链验收。

本次修复不改变 Core 科学准入、独立审核或正式 L4/L5 的既有边界。获取仍须使用符合冻结 transport 合同的运行环境；本工作区使用 `.venv-research313`，不放宽运行时身份检查。

## 2026-11-29 B3/B4 与资格分派更新

本次变更保留统一 `python -m code_engine.cli.research run`。运行顺序新增：

1. 官方元数据的早期相关性筛查（EARLY_METADATA_RELEVANCE），只决定检索候选，不授予科学适用性。
2. 实际 V3 hydration/Core handoff 后的 `observation_applicability`：逐观察绑定原问题、原文 SHA-256、Native ID、Core hash、原文坐标及变换版本。分组窗口使用已有映射器，不能把窗口坐标直接当来源坐标。原文失败立即停止依赖阶段。
3. `scientific_comparison_generation` 自动枚举受 `max-pairs` 限制的候选对，输出八轴、原文证据、明确 UNKNOWN 及条件差异，再交原 `pilot_comparison.run_comparison` 验证。自然语言问题仍来自已冻结 intake，Owner 不必手写论文对。
4. `formal_qualification_dispatch` 重新执行原 Core admission，符合资格时调用已有 v2 alignment、direction signal、candidate qualification 和 L4 context-entry 服务；报告每对和各阶段实际诊断。

默认 B3/B4 生成不发新模型请求。它只恢复抽取字段中可逐字核验的值，**不能自动理解任意改写或认定科学同义**。无法确认的字段保持 UNKNOWN，不将缺词当科学排除，不依据结果方向选对。需要语义候选评估时，未来可在全新 `configure` 中显式选用：

- `--enable-source-applicability-model` → 独立预算模型项 `scientific_inclusion_model`。
- `--enable-scientific-comparison-model` → 独立预算模型项 `scientific_comparison_model`。

这两个选项默认关闭，只生成配置，不产生批准。必须重新审阅模型、价格证明、输入/输出限额、总 dispatch/费用后，对**新配置**单独授权；旧批准不增加模型项。执行继续复用 Case ModelBudget、精确原始响应缓存、取消/恢复及未知请求阻断。模型仅能提出有引用的来源字段/语义候选，不能签发正式资格或冲突。不得复用历史 FMNT/十 Case 授权。499 个成功全文的 Case 总上限与独立深处理上限不变。

诊断与原阶段状态映射：

| 诊断 | 阶段状态 | 含义 |
|---|---|---|
| ELIGIBLE_AND_EXECUTED | COMPLETED | 对应既有服务实际执行；不是最终科学确认 |
| BLOCKED_MISSING_EVIDENCE | BLOCKED | 锚点、对照方向、上下文或其他证据不足 |
| BLOCKED_SCIENTIFIC_QUALIFICATION | BLOCKED | 来源/命题/测量或 Core 资格不满足 |
| BLOCKED_AUTHORIZATION | BLOCKED | 原 admission、独立科学审核或正式权限未满足 |
| NOT_EVALUABLE | NOT_EXECUTED | 没有可评价输入，不能当零结果 |
| EXECUTION_FAILED | FAILED | 实际执行/验证失败，保留原始结果 |

`report` 的 evidence_inventory 及隔离 Atlas Research Run 页面显示 B3 每条来源、B4 八轴和原文、正式资格/执行诊断。Owner 可对观察或论文对提交版本绑定的纠错备注；它们进入已有 Annotation、revision、AnnotationEvent 和 audit history，仍是 DEVELOPMENT_ASSESSMENT，不改写证据，也不进入科学资格输入。

**尚不能宣布完整正式科研链修复完成。** 当前 `normalization/experimental_admission.py` 明确未配置 Native V3 的可信独立科学审核 verifier；`adjudicate_pair_staging` 的权限为 staging_only，始终不能确认正式冲突。当前连接验证到已有 L3 服务及 L4 context-entry；缺少通用权威 context producer、经过独立审核的 L4b/解释依据与生产 final adjudication 绑定时，会停在该边界。不能用 Owner 开发备注、模型 MATCH、现有测试合同或假 grounding 解锁。完整正式 L4 执行与独立科学审核后的续接仍待完成；本次不部署或签发科学权限。

历史封存运行继续使用其原 stage contract；本次自动路径用 `case_stages_v6`，不会回写旧 v5 包。旧手册快照与历史测试计数保留在下面；当前具体证据以本次修复报告和原始日志为准。


## 2026-11-17 续接更新

- configure 新增 --enable-source-linkage：默认不启用；只有新配置包含 source_grounded_linkage 模型项且另行批准后，执行器才可调用既有候选模型阶段。仍需真实 V3 lineage、组件和原文证据通过原 preflight；输出只做 provisional 候选评估，materialized_links=0，不授予 trusted grounding 或正式 Core/L3/L4 权威。旧配置/批准不自动增加请求。
- 修复 case_factory 的 SemanticIntakeResult 到科学执行器 ResearchIntakeResult 的连接：复用现有转换逻辑，校验冻结计划 checkpoint、原始语义/hash 和研究问题；生成 scientific_intake.json / scientific_intake_binding.json，并记录 scientific_intake_binding 事件。转换不发送模型请求，历史调用数保留为历史记录。
- 新报告增加 evidence_inventory：逐项复制实际 Core 中的实验、干预、测量、结果和原文证据，附产物/hash、覆盖统计与比较阻断；不推导新的结论或科学资格。report.md 和隔离 Atlas 报告可查看这些记录。旧封存报告不自动改写。
- 补充非空 V3 外部响应的真实模块集成测试；不是只用空观察响应验证。仍然没有独立科学资格，也没有真实科研运行。
- B3 逐条 source-grounded applicability 输入也缺自主生成连接，B4 不能直接用元数据相关性代替该前提。正式 L2.5/L3/L4 的原资格/权限阻断保留。
- 当前仍为 UNIFIED_RESEARCH_CLI_PARTIAL_WITH_BLOCKERS。最新测试结果见集成报告。


日期：2026-11-15。当前状态：**UNIFIED_RESEARCH_CLI_PARTIAL_WITH_BLOCKERS**。

本页前部覆盖集成后的当前状态；后文保留原始只读审计，不能将旧“无统一入口/缺依赖”判断继续套用于当前源码。实际测试与变更说明见 [RESEARCH_CLI_INTEGRATION_REPORT.md](RESEARCH_CLI_INTEGRATION_REPORT.md)，用户命令见 [ONE_CASE_QUICKSTART.md](ONE_CASE_QUICKSTART.md)。

## 已实现与仍阻断的阶段

| 阶段 | 当前判断 | 真实实现和边界 |
|---|---|---|
| 环境、关键入口 import/help | IMPLEMENTED_AND_INVOKABLE | 隔离环境补齐依赖；真实循环导入修复；pyproject 注册 code-research。完整获取仍需要冻结 runtime 身份 |
| 统一单 Case CLI | IMPLEMENTED_AND_INVOKABLE | research 的 12 个真实子命令；稳定 Case、版本化 run、状态/事件、取消/恢复、报告 |
| 自然语言规划和 frozen strategy | IMPLEMENTED_AND_INVOKABLE | 复用 case_factory；真实模型规划受独立预算和批准控制。无 API 的 Case 01 准备计划保持 degraded/BLOCKED |
| 元数据检索与候选相关性 | IMPLEMENTED_AND_INVOKABLE | 复用 PartitionedNCBIClient/PilotCorpus 分页；使用冻结词项筛查 title/abstract，缺条件保留 unresolved |
| OA / license / 身份 / JATS / 正文 | IMPLEMENTED_AND_INVOKABLE | 复用原 ProspectiveSourceAcquirer 和原控制器/合同；在匹配 runtime 下用外部冻结 HTTP bytes 验证，未发真实科研请求 |
| 499 成功全文上限 | IMPLEMENTED_AND_INVOKABLE | 独立 Case 账本、身份别名、预留/未知状态、跨 run/恢复计数。并发/重开已测试；499 为上限而非目标 |
| 独立深处理容量与配对容量 | IMPLEMENTED_AND_INVOKABLE | max-deep-papers 与下载池独立；max-pairs 控制 provisional comparison 并记录未处理数，不授予 L4 资格 |
| Builder v4 / Quality v2 | IMPLEMENTED_AND_INVOKABLE | 新单 Case adapter 复用现有 backend/executor；未使用十 Case manifest。离线测试只替换外部 transport |
| Experimental V3 / Core adapter | PARTIALLY_IMPLEMENTED | 真实 V3 hydration/Core 组装调用路径已接入。空和非空观察响应均经过真实 hydration/assembly/handoff；非空工程 fixture 保留证据但没有合格科学 Core，不宣称真实科研成功 |
| source-grounded linkage 候选模型 | IMPLEMENTED_AND_INVOKABLE | configure --enable-source-linkage 显式纳入单 Case 预算并独立批准；复用原 prepare_stage / assess_stage，原组件与证据前置门控保留，不 materialize 正式链接 |
| 旧 L2 / normalization / provisional projection | IMPLEMENTED_AND_INVOKABLE | 现有模块由 pilot executor 消费；不把 Evidence Projection 冒充现代 Experimental Core |
| 泛化的权威 context / L2.5 / 合格 L3 | IMPLEMENTED_BUT_NOT_CONNECTED | 既有合同和组件存在，尚未完成任意新 Case 的通用准入 adapter。报告 eligible_L3 明确 BLOCKED |
| 合格正式 L4 | IMPLEMENTED_BUT_NOT_CONNECTED | 既有 entry/可比性/裁决合同保留，新入口尚不提供泛化正式 dispatch。报告 eligible_L4 明确 BLOCKED |
| B3 逐条科学适用性评估自动化 | PARTIALLY_IMPLEMENTED | 既有 InclusionLedger 校验器存在，新 Case 仍缺逐条 source-grounded 评估生成连接；title/abstract 词项筛查不等同 observation inclusion |
| B4 语义比较输入自动化 | PARTIALLY_IMPLEMENTED | 保留既有科学比较消费器，但缺任意新 Case 的 source-grounded 语义输入生成连接，不能注入人工结论填补 |
| 请求费用及批准 | IMPLEMENTED_AND_INVOKABLE | ResearchBudget 复用 ModelBudget，独立 single_case_research_model_spend scope，token/金额/dispatch/attempt/未知费用；预算金额不自动批准扣费 |
| 发出真实模型请求 | REQUIRES_AUTHORIZATION | 需要新 Case 显式批准、真实价格证明和凭据、--api --network。旧 pilot/FMNT 批准与 funding tranche 不能复用 |
| 真实科研网络运行 | REQUIRES_AUTHORIZATION | 本轮仅开发/冻结 transport 测试。实际可达性、供应商响应、Case 01 科学表现均未测 |
| 报告及 provisional 数据保留 | IMPLEMENTED_AND_INVOKABLE | 状态、实际来源/hash、原始模型请求/响应和费用进入封存报告；被阻断不包装成科学成功 |
| Atlas staging-only 开发交付 | IMPLEMENTED_AND_INVOKABLE | 显式 review --deliver → 标记隔离库 ReviewItem/Assignment/Audit；不会调用默认 handoff publish/sync 或更新 active registry |
| Owner 开发评判 | IMPLEMENTED_AND_INVOKABLE | 既有登录/session + 新隔离路由；评分、来源绑定、CSRF、revision、历史与 audit。只产生 DEVELOPMENT_ASSESSMENT |
| 生产审核/Gold/正式发布 | REQUIRES_AUTHORIZATION | 本轮不迁移、不覆盖、不激活生产数据，不把开发 ACCEPT/CORRECT 变为 Gold 或 trusted grounding |
| UNKNOWN 人工对账 / 预算扩容 / 全资产快照 | NOT_IMPLEMENTED | 保守阻断；不能删除账本/手改状态继续。分项导出/旧备份工具仍可按原边界使用 |

## A–F 的更新答案

**A：** 已有真实接收自然语言并创建 Research Run 的统一命令：
`python -m code_engine.cli.research run --query ... --case-id ...`。但完整正式科学链还未全通，所以仍不能说“一个命令完成全部正式科研并审核”已经验收。

**B：** 不再需要 Codex 临时串联脚本。已有的标准操作是 plan → configure/独立 authorize → run → status/logs/report → review --deliver → 隔离 Atlas Owner 评判。真实运行需要正确配置与后续明确批准，本轮没有执行。

**C：** 计划、查询、获取控制、额度与预算、现代组件调用、报告和开发级交付已可自动编排。科学资格不足仍需保持不足；评分/来源判断由 Owner 完成。不能让人工预填“科学结论”绕过断点。

**D：** 可以不用 Codex 使用终端入口和隔离 Atlas 做开发级审查；正式任意新 Case 的 L2.5/L3/L4 全链仍不具备已验收承诺。

**E：** 剩余重点是 source-grounded B4 输入自动化、权威 context/Core → 合格 L3/L4 的通用 adapter、获取 runtime 合同可移植性、未知发送对账/预算扩容/一致性备份，以及另行授权后的真实 Pilot 验收。不是再写一套科学引擎。

**F：** 按 Quickstart 使用新 CLI；遇到 BLOCKED，查看保存的真实理由和证据，使用开发审核评判，不改 gate、不挪用 pilot 批准、不临时写脚本伪造成功。

## 本轮真实 Pilot readiness

Case 01 原始自然语言及准备参数已保存：
`configs/research_cases/CASE01_QUERCETIN_HEPG2_VIABILITY.json`。

准备 run：`20261115T143400_8e5b8c23f3de`。

实际状态 **BLOCKED**；缺少付费批准/执行配置、API/网络开关、DeepSeek 凭据，离线语义计划未通过正式 readiness。该结果是正确保留的阻断。没有预填固定论文列表，没有真实下载或新付费请求。

---

# 原始只读审计快照（集成前，用于追溯）

# C.O.D.E. 端到端可用性审计

审计日期：2026-11-15（Asia/Shanghai）；HEAD `7be69e6b0cc7292af37a6290dcc9863e4038bb9d` + 审计时工作区。关联：[使用手册](OPERATIONS_MANUAL.md) · [全量命令索引](CLI_COMMAND_INDEX.md)。

## 1. 审计结论

**目前没有一个已经可用、验证可连续执行的命令，能够接收自然语言、完成你指定的现代科学全链、将单 Case 成功全文累计限制为 499 篇，并交付正式 System B Owner 审核。**

这个结论不等于没有现成 CLI 或编排代码。实际上：

1. `python -m code_engine.cli.run --query ...` 是真实自然语言 workflow；不覆盖所需现代全链与正式评审闭环。
2. `case_factory --query ...` 生成 case profile / frozen search plan，不启动科研。
3. `run_case_to_atlas --case-id ...` 是真实九阶段编排入口，但不收自然语言，当前环境导入失败，且科学链未接现代 Builder/Quality/Experimental Core。
4. `tools/run_unlimited_pilot.py` 确实串联现代组件，但要求 hash-bound Owner 执行授权、恰好十个冻结问题、禁止 paper_count_limit。它不是你要求的单 Case 产品入口。其运行记录明确不认证完整正式 L0–L6 科学链。
5. Atlas 用户/项目/审核基础设施存在；文件 staging、正式导入、assignment、人工 annotation、裁决及 Gold 是不同边界。新 linkage review 目前仅测试 staging。

本轮只阅读及帮助验证；不以历史产物、fixture 或函数名称代替真实 Case 验收。

## 2. 目标 Case 与不可变要求

> 研究槲皮素对 HepG2 细胞活力的影响。自主检索相关论文，提取实验条件与结果，对比跨论文证据，分析可能的条件差异，并提交 System B 让我审核。

必须维持：相关性优先、方向中立；OA eligibility 先于允许下载；成功全文最多 499，少于上限完全正常；不能用检索数量代替成功数；下载池与 LLM 深处理容量分离；不改变既有科学门控、schema/registry/Gold 或正式权限。本轮没有创建这个 Case、没有生成它的 frozen plan，也没有运行它。

## 3. 状态定义

| 状态 | 解释 |
|---|---|
| IMPLEMENTED_AND_INVOKABLE | 有代码及可进入的正式模块入口，本轮帮助验证成功；不代表业务执行成功 |
| IMPLEMENTED_BUT_NOT_CONNECTED | 组件存在，目标统一链没有消费/接线 |
| PARTIALLY_IMPLEMENTED | 有部分流程，缺覆盖面、产品参数、容量语义或正式闭环 |
| NOT_IMPLEMENTED | 没有发现目标能力的实现/入口 |
| BLOCKED_BY_CONFIGURATION | 当前环境/输入/依赖不满足；不能直接宣称源码缺失 |
| REQUIRES_AUTHORIZATION | 已有显式授权门控，不能从阅读请求或历史批准推导本次执行权限 |

一阶段可有多个条件；表中给主状态，并单列配置/权限限制。不会用依赖错误替代科学连接审计。

## 4. 逐阶段证据与缺口

| 阶段 | 主状态 | 代码及正式入口 | 当前连接 / 前提 / 缺口 |
|---|---|---|---|
| 自然语言 task intake | IMPLEMENTED_AND_INVOKABLE | `cli/run.py --query`、`cli/case_factory.py --query`、`cli/intake.py --query`，本轮 help 成功 | run 可生成 workflow，factory 只生成包；没有自然语言直接进入现代完整 Case 的统一入口。离线语义解析可能 blocked，不能承诺支持任意中文 |
| Research planning / frozen plan | IMPLEMENTED_AND_INVOKABLE | `case_factory.py:generate_case_package`、`query/search_planner.py`、`search/search_plan_replay.py`；factory CLI | 支持计划/版本固定；真实 LLM 规划另需 provider、API/网络许可；人工仍需确认问题/纳排/时间与 seed 语义。不是全链任务计划控制台 |
| Autonomous literature search | IMPLEMENTED_AND_INVOKABLE | `cli/ingest.py`、`cli/run.py`、`acquisition/literature_search.py` | 旧 workflow 有 PubMed 摘要获取；现代分页 corpus 另有 API/十 Case runtime。没有统一单 Case 全量分页+499成功数控制面 |
| OA eligibility / 权威来源身份 | IMPLEMENTED_AND_INVOKABLE | `fulltext/pmc_oa_client.py:check_oa_availability`、`pmcid_enrichment` 相关模块；`repair_fulltext_candidate_pmcids`、`fulltext_bridge_replay` | PMCID 校验、OA 记录/资源检查、相关性候选门均有实现；需 NCBI 可达/缓存。非 OA/无资源必须 skip，不能把 PMCID 存在当可下载 |
| OA fulltext Download / JATS parse | PARTIALLY_IMPLEMENTED | `fulltext/pmc_oa_downloader.py`、`fulltext/stage.py`；`fulltext_bridge_replay --fulltext-max-papers` | 单阶段可设 499，但无 Case 级跨重跑累计成功上限；该参数与 L1 共用，尚未形成独立下载池。授权后网络可自动执行，本轮未执行 |
| Abstract / Fulltext L1 Formal v3 | IMPLEMENTED_AND_INVOKABLE | `cli/run.py`、`cli/fulltext_bridge_replay.py`、`fulltext/fulltext_l1_v2.py` 及 draft hydration v3 / extractor | 名称 v2 模块不等于科学 schema 只到 v2；有 block/cache/completeness 机制。并非自动包含独立 Builder/Quality 管道；真实调用另需配置和授权 |
| Builder v4 | IMPLEMENTED_BUT_NOT_CONNECTED | `orchestration/pilot_case.py` builder_v4 分支；`pilot_backend.py`；历史 `scripts/run_code_pilot_bound_builder_v4_development_execution.py` | 没有正式单 Case Builder CLI，也未被 CaseToAtlas 九阶段调用；pilot 使用历史固定请求合同/manifest。开发脚本不是新研究方向入口 |
| Quality v2 | IMPLEMENTED_BUT_NOT_CONNECTED | pilot_case quality_v2；`construction/builder_quality_bridge.py` / `_v2.py`；历史 Quality 开发脚本 | 与 pilot Builder 串接、校验 identity；未接旧九阶段。Quality accepted 不授予 strict core/conflict 权限 |
| Experimental V3 → Core | PARTIALLY_IMPLEMENTED | `pilot_backend.py` V3 请求/hydration/assemble；`extraction_assets/experimental_core/assembly.py` | 能组装/保留缺失和 provisional Core；需要 source-grounded factors、measurement、result 和 linkage 权威。没有通用一键 Core materialize CLI；旧 Evidence Projection 不等价于现代 Experimental Core |
| 实体归一化 L2 | IMPLEMENTED_AND_INVOKABLE | `cli/normalize.py`、旧 workflow L2/reentry、pilot normalization_projection | 单实体 CLI 不是批量 Case L2 完成证明；现代核心与旧消费层字段桥接不能默许提高权威。网络/LLM cleaner 需单独许可 |
| L2.5 observation context / L3 candidate qualification | PARTIALLY_IMPLEMENTED | `context_attribution/offline_split.py`、`offline_candidate_qualification.py`、相关 models/services | 有离线文件级层分离、qualification 和历史 materialization；部分固定 case 脚本没有安全 --help。缺通用现代 Case 的标准 stage adapter 与状态机连接 |
| eligible L4 条件差异/可比性/裁决 | PARTIALLY_IMPLEMENTED | `context_attribution/offline_split.py`、`offline_l4_entry_gate.py`、`conflict_adjudication/offline_orchestration.py`、`first_qualified_l4_v1_candidate.py` | 有 gate/合同/离线 orchestration 和特定已合格案例工具；旧 `cli/context_attribution` 为 deprecated 混合接口。缺新 Case → authoritative context → qualified pair → eligible L4 的统一连接；不能用 sign-discordance/shadow 代替正式 L4 |
| Research report | PARTIALLY_IMPLEMENTED | `workflow/reports.py` → final_report.md/json；`run_case` → whitebox_case_report/bundle；pilot package/dataset/stage completion | 各路径有报告，但现代全链没有统一 Case 最终报告/覆盖缺口/费用/Owner交付状态；报告存在不等于完整运行 |
| Fulltext reentry / Evidence Projection | IMPLEMENTED_AND_INVOKABLE | `cli/fulltext_reentry_replay.py`、`fulltext_offline_reproject` | 当前 reentry 自动 project，不能沿用“必须另写脚本触发”的旧判断；明确保留 formal/core、context/reviewable/off-seed 边界 |
| Projection handoff / staging | IMPLEMENTED_AND_INVOKABLE | `cli/fulltext_projection_handoff_replay.py --staging-only` | 正式非激活文件 staging 路径存在且 help 成功；不会完成 Owner DB 导入/分配。需科学完整性 gate |
| Case-to-Atlas orchestration | BLOCKED_BY_CONFIGURATION | `cli/run_case_to_atlas.py`、`orchestration/{models,case_to_atlas,state_store}.py` | 九阶段存在，但本轮 --help 缺 SQLAlchemy；只接已冻结包，base max_papers=60，全文默认 policy 20、总块 200；没有 Builder/Quality/Core stages，不能把依赖修好等同目标全链完成 |
| Atlas sync / activation | BLOCKED_BY_CONFIGURATION | `cli/system_b_sync_system_a.py`、`integration/atlas_publish.py`、`system_b/system_a_sync.py` | 本轮 help 导入失败；非 dry-run 可写 DB 和 active registry，属正式写入权限边界。旧 README 提到循环导入，本轮先被缺依赖遮挡，未证明该错误已消失 |
| 现代 pilot 执行 | REQUIRES_AUTHORIZATION | `tools/run_unlimited_pilot.py --manifest --output`、`pilot_runtime.py:owner_approval` | hash-bound owner approval 校验先于 source/provider；恰好十 Case、禁止 paper_count_limit。当前 help 还被 SQLAlchemy 阻断；不能挪用历史 manifest 来执行槲皮素单 Case |
| Atlas 展示 / Owner 登录 | BLOCKED_BY_CONFIGURATION | `cli/system_b_serve_knowledge_explorer.py`、Flask `explorer_server.py` | 本轮 help 缺 SQLAlchemy。源码有 /login、session、Owner 工作区，启动要求有效 projection/DB/schema/账号/secret；没有启动或读取用户凭据 |
| 真实人工 review / annotation / adjudication | PARTIALLY_IMPLEMENTED | Explorer 路由、review_service/adjudication_service/owner_service；Owner UI | 通用评审框架已实现；导入、namespace、assignment、schema、revision、CSRF 均必要。没有正式 reviewer终端 CLI；现代新候选 linkage review 仅 test fixture staging，未开放生产 |
| 队列 / status / cancel / 全链 cost | PARTIALLY_IMPLEMENTED | run_state、orchestration state/events、run --resume、编排 resume/force-stage、pilot budget | 文件状态和阶段恢复存在；没有统一提交/取消/费用 CLI 或 durable background worker。Ctrl+C 不保证远端 API 撤销，未知发送不能盲重试 |
| Case 全资产导出 / 备份 | PARTIALLY_IMPLEMENTED | `export_case_bundle`、Atlas DB backup/restore、pilot dataset export | 能分项保存；没有涵盖科学 run/fulltext/registry/DB/annotations 的统一一致性快照 CLI |

## 5. 三条现有路径能否连续运行

### 路径一：自然语言 workflow

`run --query → intake/search/acquisition → abstract/fulltext/normalization/graph/conflict/hypothesis/validation/report` 有真实源码、参数、状态和 resume。不是每次都要临时调用内部函数才能进入基础 pipeline。

但该路径未调用现代 Builder v4 / Quality v2 / Experimental Core stages，也没有按本 Case 需求闭合正式 Owner 审核和 499 全文累计容量。`intake` 更短：代码在 L1 后推荐 Stage3，不是完整流程。

### 路径二：case_factory + run_case_to_atlas

源码 stage 顺序来自 `orchestration/models.py:STAGES`：

1. base_run
2. pmcid_repair
3. fulltext_l1
4. fulltext_reasoning_trace
5. fulltext_context_consolidation
6. reentry（现在自动触发 Evidence Projection）
7. handoff
8. atlas_sync
9. verification

实际调用链 `case_to_atlas.py:_execute`：base 直接调用 run_workflow；全文调用 replay_fulltext_bridge_from_run；reentry 调 run_replay；handoff 调 publish_completed_scientific_run；sync 与 verification 还会同步并检查 no-op。

**不是“只有 CLI 空壳、完全没编排”**。但当前入口 help 失败，不能动态验证连续性；即便未来环境可用，这个 stage 列表仍缺现代 Builder/Quality/Core/L3/eligible L4。`test_case_to_atlas_orchestration.py` 使用 FakeOrchestrator 验证状态机/恢复，不是本轮真实付费全文 Case 成功证据。

重要副作用：`handoff` 分支传入 `no_database_write=False` 并调用发布服务，而发布服务内部执行 sync；因此 `--stop-after handoff` **不是** staging-only 的同义词。要避免 activation，使用已经存在的 `fulltext_projection_handoff_replay --staging-only`；编排的研究阶段预先停在 reentry 并禁用 handoff/sync，而不是靠 stage 名称推测权限。

### 路径三：modern pilot runtime

`PilotCaseExecutor` 有 source acquisition、immutable handoff、scientific inclusion、Builder v4、Quality v2、Experimental V3 Core、source-grounded linkage、normalization、initial sign discordance、AI review、shadow alignment、context/contradiction/hypothesis、dataset/atlas export 等阶段。现代组件在这条线有真实连接，不能说它们全部只是孤立函数。

但对用户目标存在硬限制：

- `pilot_runtime.py:owner_approval` 要求 approval 文件/hash 与 manifest 绑定；scope 为 ten_case_pilot_execution。
- `run_owner_authorized` 要求十个不同 case，拒绝非空 paper_count_limit。
- `PilotCorpus.freeze_case` 同样拒绝 paper_count_limit；不是只改顶层参数就能满足 499。
- `ExistingStagesBackend` 依赖仓库历史冻结的 Builder/Quality request manifest，不是面向任意问题的统一配置包。
- `pilot_case.py` 的 scientific_stage_completion 明确 `full_L0_L6_scientific_execution=False`、`formal_scientific_authorization=False`。执行过阶段不等于所有科学合同都已满足。
- `manual_review_queue.jsonl` / dataset 导出是交付文件，不证明已写入正式 Atlas DB、已分配、已完成 Owner 审阅。新 linkage schema 本身仍是 DRAFT_NOT_APPROVED 测试权限。

`tests/test_pilot_unlimited_integration.py` 是 bounded offline integration，包含 frozen transport / fixture；本轮只读了测试，没有执行，也不以其替代真实 OA 检索、付费抽取或生产审核验收。

## 6. 499 篇的精确能力边界

| 需求 | 已有实现 | 缺口 |
|---|---|---|
| 少于 499 合法、无需凑数 | bridge 按相关性/OA/身份筛选后取候选，允许不足 | 没有自然语言层明确传达并持久化这个 Case budget 的统一选项 |
| 只允许 OA fulltext | PMC OA check/resource selection/downloader | 真正网络可用性本轮未测；不能保证所有相关论文有 OA |
| 成功下载最多 499 | bridge 的 max_papers 可限制单次候选；成功数不超过选中数 | 跨阶段/replay/重试/缓存复用的 Case 级成功去重计数与事务 gate 缺失 |
| 下载容量与深处理容量独立 | 可以用 max_total_chunks 限 L1 块；pilot 也有 budget | bridge 下载选择和 L1 共用 max_papers；九阶段没有统一独立下载/深处理参数；pilot 拒绝数量上限 |
| 相关性优先，不凑数 | 旧 bridge relevance gate；pilot 有 scientific inclusion | pilot metadata retrieval_screen 默认允许方向中立查询候选，不是科学可比性判断；不能用其无限下载行为替代本 Case 的容量合同 |
| 不降低科学/权限门 | 各自 gate、hash、schema、Owner/assignment 权限均有实现 | 必须保留；缺口不能通过开 degraded、改 status 或移用授权解决 |

不能把 `--fulltext-max-papers 499` 包装成目标容量合同已经实现；也不能把 `page_size=499` 误当上限。没有发现本仓库生产源码硬编码的 499 Case 上限。另一个现存前提是 `configs/fulltext/relevance_oa_policy.json` 的 `max_scientific_candidate_pool=50`，`candidate_selection.py` 在 OA 分类前截断候选池；传 `--fulltext-max-papers 499` 不会自动扩大它。当前没有对应 candidate-pool CLI 参数，本轮不修改此策略。

## 7. A–F 明确回答

### A. 有没有接收自然语言并启动完整 Case 的真实命令？

**没有满足本次“完整 Case”定义的可用命令。** `run --query` 真实存在且 help 成功，覆盖基础科研 workflow；`case_factory --query` 只生成包；`run_case_to_atlas` 真实存在但只收冻结包、当前 help 失败且科学连接不完整。没有 console_scripts；不应编造 `code research run`。

### B. 最接近完整流程的现有命令组合？

设计上最接近的是 **case_factory → 检查冻结包/readiness → run_case_to_atlas → Atlas serve → 人工 review**。后两类关键入口本轮受依赖阻断，而且这条组合仅旧科学链。

真实可复制的入口验证命令：

```bash
cd /home/vincent/project/conflict-oriented-discovery-engine
conda activate code_env
export PYTHONPATH="$PWD/src"
export PYTHONDONTWRITEBYTECODE=1
python -m code_engine.cli.case_factory --help
python -m code_engine.cli.check_case_readiness --help
python -m code_engine.cli.run --help
python -m code_engine.cli.run_case --help
python -m code_engine.cli.fulltext_bridge_replay --help
python -m code_engine.cli.fulltext_reentry_replay --help
python -m code_engine.cli.fulltext_projection_handoff_replay --help
```

这些本轮 exit 0。`run_case_to_atlas --help`、`system_b_serve_knowledge_explorer --help`、`system_b_sync_system_a --help` 本轮 exit 1，最先错误为缺 SQLAlchemy，不列作成功。

没有可用一键编排时，最接近的阶段命令是 `run_case → repair_fulltext_candidate_pmcids → fulltext_bridge_replay → fulltext_reentry_replay（自动 projection）→ fulltext_projection_handoff_replay --staging-only`，具体参数/前提见使用手册。它们的 help 已验证，业务未执行；不是现代全链，不应机械重复已成功的全文 L1 付费阶段。

### C. 人工与自动分别有哪些？

| 可在各自现有路径自动执行（需输入/配置/许可） | 必须人工或目前需维护人员完成 |
|---|---|
| 计划生成与冻结、PubMed 检索、部分 OA eligibility/下载解析、摘要/全文 L1 | 确认研究范围、冻结计划和预算；解决当前环境依赖/导入失败 |
| 旧 L2/图/冲突/假设/报告，reentry/projection，受门控 handoff | 选择使用哪条路径、提供有效前阶段输入；统一新组件接线目前缺失 |
| 已冻结包九阶段的状态/缓存复用/恢复（源码已接，当前不可调用） | 控制正式 activation/DB 写入授权；不能从 --network 推导正式发布权限 |
| 十 Case 授权 pilot 内的 Builder/Quality/V3 及 provisional 比较/导出 | 来源/实验缺失与无法确定的 linkage 需人工审阅或保持不足，不可伪造 |
| Atlas 可保存合法 annotation、revision、分歧状态与裁决 | 配置 Owner/project/namespace/assignment，reviewer 双审、adjudicator 裁决；Gold 另有治理 |

新 Case 不能通过“人工作为 Codex 临时写脚本”弥补后仍宣称普通软件已经可用。

### D. 能否不用 Codex，从终端启动 Case 并在 System B 完成审核？

**按你的完整目标，当前不能。** 基础 workflow 可独立从终端启动，Atlas 也有真实服务与审核框架，二者在设计上不依赖 Codex 运行；但当前安装、现代科学接线、499容量合同和正式新候选交付闭环未完成。不能给出“已可完成”的承诺。修好依赖后，已有兼容冻结包可能可走旧编排，这是需要另行验收的较窄范围。

### E. 最小补齐项（仅列缺口，本轮不开发）

| 优先项 | 最小需要补齐的接口 / 连接 | 复用与边界 |
|---|---|---|
| 运行基础 | 可移植 runtime dependency 声明/安装；修复并验证 run_case_to_atlas、sync、serve 导入 | 不改科学 gate；重新 help + offline 合同验收；不能停在安装成功 |
| 统一单 Case CLI | 一个真实入口接受自然语言/已冻结包，持久 case/run ID，支持 plan/execute/status/resume/cancel/report | 复用 case_factory 和状态机；名称由后续实现确定，本文不发明可运行命令 |
| 阶段编排 | 将 Builder v4 → Quality v2 → V3 → Experimental Core → L2/L2.5 → L3 → qualified L4 接入单 Case stage adapters | 复用 pilot 组件与既有合同；把 blocked/insufficient/zero result 作为合法终态，不强迫 formal success |
| 容量和成本 | Case 级去重成功全文计数 ≤499；OA/relevance/identity gate；独立下载与深处理容量、预算/usage、未知发送状态 | 不把 metadata page size 或候选 cap 当成功 cap；不移除现有科学权限；现有 ten-case no-cap pilot 需另有适配，不能偷改限制 |
| 统一报告与交付 | 一份覆盖每阶段、证据来源、条件差异、缺口、调用费用、终态的报告；source/hash-bound review package → 合法 Atlas import → project/assignment | staging/activation/人工 scientific acceptance 分离；正式 linkage schema/权限须按已有治理批准；不可开启测试 fixture 代替生产 |
| 安全操作 | 持久取消/恢复和 in-flight 处理，统一成本与状态查询，全资产一致性导出/备份指引 | 复用 run_state/state_store/ModelBudget，不盲目重发付费请求，不覆盖 immutable run |

不需要另起一套科学引擎；需要把已有组件收敛成真实单 Case 用户接口和受控交付协议。正式 queue/worker 是否必须引入由产品选择决定；前台单进程也可作为最小版本，但必须给出可追踪状态和可恢复语义。

### F. 今后怎样使用，而不是继续开发？

在当前版本，把帮助已验证的分阶段工具当作现有功能：冻结研究包、审阅计划/readiness、按已授权的现有路径运行、查实际状态和完整性、输出 staging，再在权限允许的正式 UI 审核。仅仅查看现有 run/report 和已有 Atlas 项目不需要重新科研。

对于本次槲皮素完整 Case，**目前应停在“尚无符合要求的标准启动入口”**。在最小缺口补齐并验收之前，不再把临时脚本、十 Case pilot 改用、手动 JSON/SQL 操作列为你的日常使用流程；也不推荐现在发起可能超出容量或重复计费的科研运行。

## 8. 验证记录和未做事项

- 使用 Python 3.11.15；已安装项目 4.0.0a0，entry_points=[]；pyproject.toml 无 project.scripts。
- 68 个 cli 模块：53 个 help exit 0、15 个导入失败；其中 visualize 为明确未实现占位。另验证 9 个包模块和 5 个工具的帮助，详细原始输出在索引。
- 缺依赖最先表现为 `No module named 'sqlalchemy'` 或无法从 alembic 导入 command。没有临时 stub、monkeypatch 导入或调用内部函数伪造 CLI 成功。
- 阅读 README、环境/操作文档、源码、配置模板、迁移文件、真实参数及相关测试；历史文档与当前代码不一致时以当前代码和本轮实际错误为准。
- 本轮未运行任何真实 Case、业务 dry-run、数据库 health/migration/backup/init、服务启动、网络请求、模型 smoke、测试 fixture 或 Gold/registry/权限操作。
- 保留原有未提交改动，只生成指定三份文档。未修改 `.env`、源码、数据库、正式配置、科学门控、schema、registry 或评审权限。
- 另核对到 `atlas_db_check` 会经 engine 创建目录/设置 WAL PRAGMA，非严格只读连接；`atlas_db_backup` 还会写源 DB 的 backup_created 审计记录，均未业务执行。

`CODE_USER_OPERATIONS_AUDIT_COMPLETE`
