# 单 Case 最少操作手册

## 2026-12-01 当前全量入口

新任务默认 `exhaustive` + `machine-reviewed-v1`，不再使用 499 篇下载、20 篇深处理、100 对比较的选择截断。论文与窗口进入持久化队列，跨批次全局生成科学命题候选，保持 V3、A 双路审核及原门控。具体命令、预算和恢复语义见 [全量文献模式](EXHAUSTIVE_RESEARCH_MODE_20261201.md)。

历史请求继续 bounded；显式旧容量参数也进入 bounded 兼容路径。下面按日期保留的旧开发合同、容量和历史验收文字不能作为新全量模式的当前状态。执行完成、科学准入、正式发布分别报告。新槲皮素自然语言任务须单独批准新预算，旧 20 美元验收账本保持封存。

## 2026-11-30 系统 A 双路机器审核与自动发布

新模式按 `docs/contracts/system_a_machine_review_policy_v1.md` 执行。System B 只做数据质量审核、统计和只读展示，不参与 A 的科学决策。

- 新 `configure` 增加 `--scientific-policy machine-dual-review-v1`，然后按现有流程对完整新配置授权；`run` 增加 `--execution-profile machine-reviewed-v1`。默认 V3 不变，V2 仍由 `--enable-joint-extraction-v2-candidate` 单独启用。
- A 的待审项使用 `a-review-queue --case-id CASE` 查看。`a-submit-review --case-id CASE --review-file FILE --reviewer-id ID` 接收 `queue_item_id` 与完整 `review`，包括所需 criteria、factors、引用和 overall。只有本地 A 操作者的版本绑定记录可恢复，B 的备注/Gold 不能代替。之后使用原 `resume` 创建新运行。
- `a-results --case-id CASE` 重验并输出有效结果；`--offline` 使用隔离测试命名空间。正式输出在 `research_runs/CASE/machine_results/atlas_snapshot.json`，历史在 `results.sqlite`。签发密钥位于 Case 的私有 `.machine_authority`，不得复制到报告或 B。
- Atlas 的冲突页通过只读 `/api/system-a-machine-results` 展示结果与限定，默认读取仓库 `research_runs`；自定义运行根目录时设置 `SYSTEM_A_RESEARCH_ROOT`。盲审角色不能读取该新增结果接口。
- 有界真实验证命令为 `accept-machine --case-id CASE --execution-config CONFIG --source-manifest MANIFEST --api --network`。manifest 的 scope 固定为 `BOUNDED_SYSTEM_A_DEVELOPMENT_ACCEPTANCE`，包含 question、scientific_scope 和两项 sources（identity、article_path、source_sha256、window_id）。只验证明确窗口，不能算全文或完整科研验收。费用与正常 run 共用该 Case 的 `costs.sqlite`，不得通过新 Case 重置本次授权额度。
- 有界验收恢复应重复相同的 `accept-machine` 命令与固定 manifest，复用同一账本及精确响应缓存；通用 `resume` 不会把该工作流误当作新的检索研究执行。普通研究运行仍使用 `resume`。

本次真实 V3 / V2 验收、费用和仍未覆盖的正式科研路径见 [实现与验收报告](SYSTEM_A_MACHINE_IMPLEMENTATION_REPORT_20261130.md)。以下章节保留前序开发模式与历史操作说明；其中“尚未真实 smoke”“未配置科学 verifier”不代表新机器模式的当前实现状态。

## 2026-11-30 提取资产与 V2 候选路径

统一研究入口继续默认使用 Experimental V3。新运行自动留存提取源窗口、请求、解析前的原始响应字节、解析候选、字段证据、覆盖台账和按源窗口去重的补提取需求。补提取需求只供审阅，不自动发送请求。旧缓存仅有 JSON 对象时，明确标记为重建快照，不补造原始字节来源。

需要额外运行 Observation + Context V2 候选提取时，在新 `configure` 命令中加入 `--enable-joint-extraction-v2-candidate`。它添加独立预算项 `joint_extraction_v2_candidate`，每个符合前置条件的源窗口增加一次候选请求；V3 继续执行。新配置须按原流程单独批准，旧批准不会扩展。V2 默认关闭，仍为 `not_activated`，尚未通过真实 smoke；其输出不替换 V3、不转换为正式 Core，也不影响 B3/L3/L4 的科学资格。候选校验失败会保留有效的 V3 记录；预算和未知发送错误继续阻断运行。

V3 Context 字段与 V2 scope/local Context 都进入既有 Context 资产模型，保留原文、引用、未知值和未解决的标准化状态。共享 scope 不自动传播。报告及隔离 Atlas 页面可查看 `extraction_assets`、`context_assets` 和 `joint_extraction_v2`。这些都是候选资产；即使 Core 软件准入通过，仍需可信独立 Context 审核，不能据此生成正式 L4 权威 Context。本次没有发送真实模型请求，也未完成正式 L4/L5 科研全链验收。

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


当前交付状态：**UNIFIED_RESEARCH_CLI_PARTIAL_WITH_BLOCKERS**。

统一入口已经存在并经过离线测试；可以独立进行计划、状态、日志、取消/恢复、报告和隔离 Atlas 开发审核。现代组件已通过单 Case adapter 接入。**正式科学 L3/L4 通用准入执行仍未接通；不能承诺完整科研成功。** 本文真实运行段仅供你今后明确授权后执行，本轮没有执行。

## 1. 进入已经修好的隔离环境

```bash
cd /home/vincent/project/conflict-oriented-discovery-engine
source .venv-research313/bin/activate
export PYTHONDONTWRITEBYTECODE=1
python -m code_engine.cli.research --help
python -m pip check
```

该环境为 Python 3.13.12，未改原 code_env。需要重建时：

```bash
/home/vincent/miniconda3/bin/python -m venv --system-site-packages .venv-research313
.venv-research313/bin/python -m pip install -r requirements-research.lock
```

依赖声明在 pyproject.toml；requirements.txt 是便携入口；requirements-research.lock 记录此次测试依赖及传递版本；environment.research.yml 提供轻量 Conda 方案。安装会访问包源，不会调用科研 API。

**额外限制：** 现有 OA 获取控制器还验证原解释器、stdlib 绝对路径及文件 hash。仅 Python 版本相同，不保证在另一台机器/新 Conda prefix 通过；readiness 会报告 FROZEN_ACQUISITION_TRANSPORT_RUNTIME_MISMATCH。不能用 monkeypatch 绕过它。当前仓库还依赖已存在的冻结 Builder/Quality 请求合同。

## 2. 先离线查看 Case 01

Case 原始问题已保存为 configs/research_cases/CASE01_QUERCETIN_HEPG2_VIABILITY.json，且已通过 CLI 生成一项离线准备 run，**未启动研究**。

```bash
python -m code_engine.cli.research status --case-id CASE01_QUERCETIN_HEPG2_VIABILITY
python -m code_engine.cli.research logs --case-id CASE01_QUERCETIN_HEPG2_VIABILITY --tail 20
python -m code_engine.cli.research readiness --case-id CASE01_QUERCETIN_HEPG2_VIABILITY
python -m code_engine.cli.research report --case-id CASE01_QUERCETIN_HEPG2_VIABILITY
```

当前 BLOCKED 是真实结果：没有付费批准、没有 API/网络开关、没有凭据，离线语义规划未通过正式门控。不会把它变成“已就绪”。

要自行建立新的离线计划版本：

```bash
python -m code_engine.cli.research plan \
  --case-id CASE01_QUERCETIN_HEPG2_VIABILITY \
  --query '研究槲皮素对 HepG2 细胞活力的影响。自主检索相关论文，提取实验条件、处理剂量、时间、测量方法、对照及结果，比较跨论文科学证据，分析潜在条件差异，生成带有来源约束的研究报告，交付 System B 供我审核。' \
  --max-downloads 499 --max-deep-papers 20 --max-pairs 100 \
  --offline --no-api --no-network
```

每次创建新 run，不覆盖已有结果；同 case_id 的研究问题不可替换。无外部响应的离线计划是 deterministic/degraded 计划，不假装 LLM 自主规划通过。

## 3. 未来实际运行：先配置，再单独批准

以下步骤本轮**未执行**。需要真实的 provider pricing proof 文件，格式为 models → 模型名 → input_ceiling_usd_per_million / output_ceiling_usd_per_million；数值须由你核实，不能采用测试 fixture 价格。configure 只绑定这份文件，不独立认证价格真实性。

```bash
python -m code_engine.cli.research configure \
  --case-id CASE01_QUERCETIN_HEPG2_VIABILITY \
  --output research_runs/case01.execution.json \
  --pricing-proof '<真实且已核实的价格证明.json>' \
  --model deepseek-flash \
  --model-budget-usd '<本Case美元硬上限>' \
  --max-request-usd '<单请求最大预留美元>' \
  --max-dispatches '<最多dispatch数>' \
  --max-input-tokens 131072 --max-output-tokens 32768 --max-attempts 1
```

如需额外的 source-grounded linkage 候选模型评估，在上述 configure 命令末尾添加 --enable-source-linkage，再按下面步骤独立批准新配置。这会占用同一 Case 预算和 dispatch 配额，仍受原 V3/证据门控限制，不会自动形成正式链接。默认不启用；已有配置和批准不可原地加项。

此时状态仍是 AUTHORIZATION_REQUIRED。预算参数不会自动批准扣费。只有你决定授权时才运行独立批准命令：

```bash
python -m code_engine.cli.research authorize \
  --execution-config research_runs/case01.execution.json \
  --confirm-model-spend
```

批准与本 Case、模型、价格及控制参数 hash 绑定；不复用十 Case pilot 或历史预算授权。配置/批准文件存在后拒绝无意覆盖；不要手改已批准配置。预算增加/未知请求对账尚无产品命令，会保持阻断。

在 shell 中安全设置凭据（服务不读取假 key）：

```bash
read -rsp 'DeepSeek API key: ' DEEPSEEK_API_KEY
export DEEPSEEK_API_KEY
```

将来你明确批准运行后，真实命令是：

```bash
python -m code_engine.cli.research run \
  --case-id CASE01_QUERCETIN_HEPG2_VIABILITY \
  --query '研究槲皮素对 HepG2 细胞活力的影响。自主检索相关论文，提取实验条件、处理剂量、时间、测量方法、对照及结果，比较跨论文科学证据，分析潜在条件差异，生成带有来源约束的研究报告，交付 System B 供我审核。' \
  --max-downloads 499 --max-deep-papers 20 --max-pairs 100 \
  --model-budget-usd '<与批准配置一致的上限>' \
  --execution-config research_runs/case01.execution.json \
  --api --network
```

run 内的 planner、Builder、Quality、V3 请求均经过 Case 账本。499 是跨 run/恢复累计去重成功上限；20 是这一 run 的可配置深处理论文容量，二者独立。当前价格/模型适配只支持冻结合同使用的 DeepSeek / deepseek-flash。OA、许可证、来源身份、正文、相关性、科学资格任一不满足，保留失败/不足并停止或跳过对应阶段。**当前正式 L3/L4 仍会阻断，不会因上游有输出就执行。**

若只希望付费生成计划，可用同样参数的 plan 子命令；它在保存计划后停止，不获取论文。实际是否调用 provider 仍要求独立批准、--api --network 和有效配置。

## 4. 状态、取消和恢复

```bash
python -m code_engine.cli.research status --case-id CASE01_QUERCETIN_HEPG2_VIABILITY
python -m code_engine.cli.research logs --case-id CASE01_QUERCETIN_HEPG2_VIABILITY
python -m code_engine.cli.research cancel --case-id CASE01_QUERCETIN_HEPG2_VIABILITY
python -m code_engine.cli.research resume --case-id CASE01_QUERCETIN_HEPG2_VIABILITY
```

默认针对最新 run；使用 --run-id 可指定版本。resume 创建新版本，验证并复用旧 checkpoint/精确响应缓存，旧结果保持封存。它沿用旧配置；离线禁用 API 的准备 run 不会经 resume 自动变成在线运行。

cancel 在安全边界生效，不能保证撤回已发送请求。DISPATCHED/UNKNOWN 保留最大预留，恢复不盲目重发。尚无未知请求人工对账 CLI，请保留阻断；不要删除 ledger 或修改 state 以继续。

run/resume 退出码：0 为控制操作正常完成，2 为 BLOCKED/AUTHORIZATION_REQUIRED/CANCELLED，3 为 PARTIAL_WITH_BLOCKERS。plan 退出 0 只表示计划操作已完成，请检查 JSON 中的实际状态。不要用退出 0 证明科学结果成立。

## 5. 将实际报告交给隔离 Atlas

首次创建一个**全新**开发审核数据库并交互输入 Owner 密码：

```bash
python -m code_engine.cli.research init-review \
  --database-path research_runs/atlas_development/atlas.db \
  --owner-username owner --display-name 'Research Owner'
```

该命令只对新路径初始化现有 Atlas schema，创建明确的 DEVELOPMENT_RESEARCH_RUN 标记与空展示目录；拒绝已有数据库，不迁移生产。无需手改 JSON/SQL 或科学 registry。已有正式 Atlas 用户库不会被复制或更改。

将已有 run 报告导入并分配给这个 Owner（只有显式 --deliver 才写库）：

```bash
python -m code_engine.cli.research review \
  --case-id CASE01_QUERCETIN_HEPG2_VIABILITY --deliver \
  --database-url "sqlite:///$PWD/research_runs/atlas_development/atlas.db" \
  --owner-username owner
```

会校验封存报告和证据 hash，输出真实审核 URL；没有 handoff sync、active projection 更新或正式科学发布。默认 review 只查询已交付位置，没交付时返回 NOT_DELIVERED。

启动现有 Atlas 服务（需先在 shell 导出稳定 ATLAS_SECRET_KEY）：

```bash
python -m code_engine.cli.system_b_serve_knowledge_explorer \
  --display-kg-root research_runs/atlas_development/display \
  --database-url "sqlite:///$PWD/research_runs/atlas_development/atlas.db" \
  --require-database --require-auth --host 127.0.0.1 --port 8765
```

打开 review 输出的 URL，按现有登录流程登录 Owner。查看问题、计划、实际阶段、来源/证据、费用与阻断；多选需要绑定的来源，逐项填写 CORRECT / PARTIAL / INCORRECT / NOT_ASSESSABLE 和备注，再保存。服务保留 annotation revision、完整历史、audit 和 assignment，冲突 revision 返回 409。

这些都是 DEVELOPMENT_ASSESSMENT；不生成 Human Gold、trusted grounding 或 formal scientific admission。测试/开发 scope 不激活生产数据。Ctrl+C 停止本机服务。

## 6. 当前必须知道的局限

- 离线测试通过，不等于槲皮素研究或真实模型/网络已通过；本轮真实科研请求数为零。
- V3 空响应/缺实验 Core/linkage 会保留不足；正式 L2.5/L3/L4 的通用合格输入编排尚未完成。
- 当前规划/提示词/获取控制器仍依赖仓库既有冻结合同与特定 runtime 身份，尚不能承诺任意新机器直接安装即运行全链。
- 通用 B4 语义比较输入、正式 L3/L4 dispatch、未知发送人工核对、预算扩容，以及真实新 Case 科学验收仍是阻断项。
- 常用运行不需要 Codex 或临时脚本；当软件明确 BLOCKED 时，不能用手工结论、改文件或旧 pilot 授权替它补出成功。

测试与变更/回滚说明见 [RESEARCH_CLI_INTEGRATION_REPORT.md](RESEARCH_CLI_INTEGRATION_REPORT.md)。
