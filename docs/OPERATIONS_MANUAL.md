# C.O.D.E. 系统使用手册（Unified Research CLI 集成版）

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


日期：2026-11-15。当前验收状态：**UNIFIED_RESEARCH_CLI_PARTIAL_WITH_BLOCKERS**。

本页前半部分描述本轮代码的真实行为；文末保留原始只读审计快照，便于追溯。**快照中的“无统一 CLI / 无 console_script / 缺依赖”等旧结论，不代表集成后的当前代码。**

## 1. 普通用户从这里开始

逐条可复制的完整操作见 [ONE_CASE_QUICKSTART.md](ONE_CASE_QUICKSTART.md)。入口：

```bash
cd /home/vincent/project/conflict-oriented-discovery-engine
source .venv-research313/bin/activate
python -m code_engine.cli.research --help
# 等价的已安装 console script
code-research --help
```

真实子命令：plan、run、status、logs、resume、cancel、report、review、readiness、configure、authorize、init-review。没有用内部函数或测试脚本伪装用户入口。

- plan 保存版本化问题、case_factory 产物、冻结计划与门控结果。默认无模型；需要模型规划必须独立批准并显式 --api --network。
- run 经统一账本调用现有获取与现代科学组件。--dry-run 不运行科研；--no-api/--no-network 为否决开关。
- status / logs / report 读取实际状态、事件、来源和费用；不调用模型。
- cancel 请求安全停止；resume 创建新 run、校验 checkpoint/精确响应 cache，原封存结果不覆盖。
- configure 绑定真实价格证明并生成预算配置，不产生批准。authorize 是独立、显式、绑定本 Case 的费用批准操作。
- review 默认只定位交付结果，显式 --deliver 才导入与分配到标记隔离库；init-review 只创建全新开发审核库。

run/resume 退出 2 表示阻断/缺授权/取消，3 表示有产物但 PARTIAL_WITH_BLOCKERS；0 也不能自动解释为科学成功。plan 的状态须看 JSON；允许生成一个明确 BLOCKED 的计划结果。

## 2. 当前架构及已接通的边界

System A 负责科学文件和科学 gate。新 research/runner.py 只提供控制面，复用 case_factory 的计划/冻结合同、PilotCorpus/PartitionedNCBIClient 的分页元数据、ProspectiveSourceAcquirer 的既有 OA/JATS/许可证/正文/来源合同，以及 PilotCaseExecutor + ExistingStagesBackend 的 Builder v4、Quality v2、Experimental V3/Core 和 provisional 下游。没有另起一套科学推理引擎。

CaseToAtlasOrchestrator 原九阶段与 resume 行为保留，导入已修复。**新 Research 路径不调用其默认发布/sync**，因为旧 handoff 阶段会隐含修改 active projection/DB；新交付直接使用明确开发 scope 的 Atlas review 服务，不借“staging”名称做 activation。

System B 使用已有 Flask、用户/session、ReviewItem、Assignment、Annotation、AnnotationEvent 和 AuditEvent。新审核项只处于标记隔离数据库的 test namespace，项目 description=DEVELOPMENT_RESEARCH_RUN。Owner 的评分为 DEVELOPMENT_ASSESSMENT，始终 human_gold=false、scientific_authorization=false、trusted_grounding=false；正式评审和 Gold gate 不放宽。

**仍未接通：** 自动为任意 Case 生成 source-grounded B4 比较语义输入、将符合条件的现代 Core/context 通用接入正式 L2.5/L3/L4。新报告明确记录 eligible_L3 / eligible_L4 为 BLOCKED；并不是已实现全部正式科研流程。

## 3. 环境安装与入口验证

pyproject.toml 已声明便携核心运行依赖及 dev extra，requirements.txt 不再引用构建机 file:// wheel。requirements-research.lock 固定此次测试直接及传递版本。environment.research.yml 是轻量方案，原 environment.yml 仍保留历史完整环境并补上缺失 Atlas 依赖。

已创建两个隔离环境，原 code_env 未安装/卸载任何包：
- .venv-research：基于原 code_env 的 Python 3.11.15，补齐 SQLAlchemy/Alembic/pytest，关键五入口 help 成功。
- .venv-research313：Python 3.13.12，匹配既有 OA transport 的冻结解释器/stdlib 身份，完成本轮完整离线集成；pip check 通过。

当前科学获取合同还绑定原 stdlib 绝对路径/hash，不能声称只 pip install 就在任意机器跑通。readiness 会先检验并阻断不兼容 runtime，不通过永久 monkeypatch 处理。未来迁移到另一 runtime，需要正式版本化运输合同兼容验收。

```bash
python -m code_engine.cli.case_factory --help
python -m code_engine.cli.run --help
python -m code_engine.cli.run_case_to_atlas --help
python -m code_engine.cli.system_b_sync_system_a --help
python -m code_engine.cli.system_b_serve_knowledge_explorer --help
python -m code_engine.cli.research --help
```

上述入口在本轮隔离环境均实际通过。sync 的真实循环导入通过 integration/__init__.py 的延迟服务导入修复；没有空模块或 monkeypatch。

## 4. 科研任务、容量与模型预算

原始自然语言由 Owner 提供，planner 自主生成查询；case_factory 的语义、方向中立和 frozen-plan gate 原样保留，不通过降低阈值取得“成功”。

--max-downloads 为 1..499，Case 级、跨 run/恢复累计的去重成功上限。SQLite 账本在任何获取前对 PMID/PMCID/规范 DOI 绑定/占槽，只有正文/hash 验证后结算成功；UNKNOWN/RESERVED 保守占槽。OA 不可用不消耗成功额度，但保留失败记录。不同身份冲突需核对，不能用重复别名绕过上限。

--max-deep-papers 是独立的 per-run 深处理容量；先按真实 OA/source gate 获取到下载上限，再选择深处理子集。新路径不复用旧 max_scientific_candidate_pool=50 和下载/L1 共享 max_papers；原旧策略保持不变。新元数据相关性门按冻结 primary 与 endpoint/context terms 筛查官方 title/abstract，无法建立时标为 unresolved，不为了凑数下载不相关论文。该保守词项筛查会漏掉仅全文含条件或同义表达的论文，是当前覆盖限制。

--max-pairs 限制现有 provisional comparison 的候选配对数，记录未处理数量；不创造 L4 准入。完整原文窗口与模型 token 预算仍受原合同控制，不静默截断来塞进请求。

ResearchBudget 复用 ModelBudget 的事务、费用预留/结算与 retry 限制，使用独立 single_case_research_model_spend 批准 scope。控制包括输入/输出 token、单次预留费用、Case 硬预算、最多 dispatch、最多 attempt、模型/价格证明身份。status 将 settled / reserved / unknown 以 nUSD 列出；除以 1e9 为美元。测试 ledger 明确为 fixture，不计作真实费用。

API key 通过进程环境提供；不会把 CLI 预算金额当成扣费许可。定价证明由操作员核实，本软件只绑定/校验文件，不宣称认证供应商价格。历史 pilot_model_spend、旧 FMNT 批准和 funding tranches 不可注资新单 Case 账本。

## 5. 产物、状态、日志、取消与恢复

默认目录：

```text
research_runs/<case_id>/case.json
research_runs/<case_id>/downloads.sqlite
research_runs/<case_id>/costs.sqlite             # 真实调用账本（有批准后才建立）
research_runs/<case_id>/costs-offline.sqlite     # 显式回放测试账本
research_runs/<case_id>/planner_requests/
research_runs/<case_id>/shared_model_cache/
research_runs/<case_id>/runs/<run_id>/
    request.json
    state.json
    events.jsonl
    plan/<case_id>/
    acquisition_plan.json
    science/<case_id>/
    scientific_package.json
    failure.json                               # 有异常时
    report.json
    report.md
    sealed.json
    cancel.request.json                        # 请求停止时
    review_delivery.json                       # 显式交付后
```

run_id 每次新建，request hash 固定；阶段事件含输入/输出 hash、科学资格和链式 hash，报告附实际原始文件内容与来源 hash。report 校验封存 report/state；恢复验证计划文件 checkpoint，改变输入不得复用旧结果。未知发送保留 DISPATCHED/费用预留，精确缓存缺失也不会盲重发；尚无人工核对解除阻断 CLI。

离线 transport recording 只允许外部 search/metadata/HTTP bytes/model response，不能直接注入 Core、科学结论或 stage-success。必须 --offline；--no-api/--no-network 会否决回放执行。离线来源 inventory 与真实来源模式隔离，不能把回放获取自动当成新网络获取。

没有后台 worker；是有持久状态的前台 CLI。Ctrl+C 不是远端请求撤回。cancel 先写独立请求文件，执行器在边界停止；resume 创建版本化 continuation，不改旧 sealed 结果。已发送但状态未知的调用不会因“恢复”重新收费。

## 6. Owner 开发审核、数据保存与停止

init-review 只接受全新路径，使用现有 migration 初始化新库、创建 Owner 和 scope marker；已有目标拒绝，不自动迁移生产。review --deliver 在打开 engine 前验证隔离 marker，再检查数据库 scope/项目，保存 ReviewItem 并分配给明确 Owner。不会调用 sync、创建 active projection 或写生产库。

启动命令和 URL 见 Quickstart。UI 支持查看研究问题、计划、检索/下载、Builder/Quality/V3/Core 与下游状态、报告和费用；可选择原始 artifact 绑定评分。评分项为规划、相关性、事实、对照、剂量、时间、测量、方向、跨论文可比性及证据支持，采用 CORRECT / PARTIAL / INCORRECT / NOT_ASSESSABLE + 备注。保存要求登录 Owner、assignment、活动 test 项目、CSRF、预期 revision、来源 hash；保留 annotation events 和 audit。过期 revision 返回 409；不增加正式 reviewer/adjudicator 权限。

退出服务用 Ctrl+C。备份时保留整个 Case 目录、sources、ledger、immutable run、共享模型请求/响应 cache，以及对应隔离 Atlas 数据库/展示目录/marker。SQLite 在线备份须使用一致性 backup 工具；旧 atlas_db_backup 会写源库审计记录，不是只读操作。新 CLI 未提供全资产一致性 backup 或未知账单 reconciliation；不要删除 ledger 来恢复。

数据恢复/回滚与本轮数据库影响详见 [RESEARCH_CLI_INTEGRATION_REPORT.md](RESEARCH_CLI_INTEGRATION_REPORT.md)。不要使用 git reset --hard：工作区原本就有其他未提交研究修改。

## 7. 当前错误的用户处理

| 状态/错误 | 操作 |
|---|---|
| AUTHORIZATION_REQUIRED | 先提供正确 Case 的预算/价格配置，再由本人单独批准；不借旧 pilot 授权 |
| FROZEN_ACQUISITION_TRANSPORT_RUNTIME_MISMATCH | 使用匹配冻结身份的原 Python 环境；不改 gate |
| FROZEN_PLAN_NOT_READY | 看 planner 原始状态/警告；离线 degraded 计划不提升为就绪 |
| metadata relevance unresolved / non-OA | 保留覆盖缺口，允许不足 499；不扩入无关文献凑数 |
| UNKNOWN/DISPATCHED | 保留阻断与最大费用预留，等待核对；不手改状态或重发 |
| Core/linkage不足、eligible_L3/L4 BLOCKED | 查看上游 provisional 证据并做开发评分；不伪造正式结果 |
| NOT_DELIVERED | 显式交付到已标记隔离库，不是 activation |
| 403 / 409 | 核对 Owner、assignment、CSRF；刷新并基于最新 revision 保存 |
| sealed/checkpoint hash drift | 停止复用，保留原文件排查；不得覆盖历史模型输出 |

---

# 原始审计快照（集成前；下列命令状态不是本轮更新后的验证结果）

# C.O.D.E. 官方使用手册（现状审计版）

审计日期：2026-11-15（Asia/Shanghai）。仓库 HEAD：`7be69e6b0cc7292af37a6290dcc9863e4038bb9d`，版本 `4.0.0a0`。以本轮工作区源码为准，包括原有未提交修改；不是只审计 HEAD。本文仅新增文档，没有执行科研、联网、调用模型、迁移或修改数据库。

## 1. 先明确能怎样使用

**目前不能把你提出的完整流程作为已可用的普通软件功能。** 有自然语言运行入口 `code_engine.cli.run --query`，有生成 case 包的 `case_factory`，也有接收已冻结 case 包的 `run_case_to_atlas`。但后者本轮连 `--help` 都被依赖缺失阻断，而且没有接入现代 Builder v4 → Quality v2 → Experimental V3 Core 全链。不能把它的名字或 description 中的 end-to-end 当作完成证明。

可立即使用的范围是本轮通过帮助验证的分阶段入口；是否能业务执行仍取决于输入、依赖、配置、科学门控和授权。完整命令、参数及副作用见 [CLI_COMMAND_INDEX.md](CLI_COMMAND_INDEX.md)，完整性判断及 A–F 回答见 [END_TO_END_READINESS.md](END_TO_END_READINESS.md)。`AVAILABLE_AND_VERIFIED` 仅表示帮助入口验证成功，**不是实际科研运行成功**。

所有后续业务命令均为今后操作说明，本轮没有执行。含 `<...>` 的值必须替换为真实产物路径；不要把占位符原样运行。

## 2. 架构与职责

| 层次 | 实际职责 | 关键源码 |
|---|---|---|
| System A workflow | 问题解析、检索计划、PubMed 摘要获取、L1、实体归一化、证据图、冲突、假设、验证、报告 | `src/code_engine/workflow/{models,orchestrator,steps}.py` |
| 全文路径 | PMID/PMCID 身份校验、PMC OA 资源检查、JATS 获取与解析、Formal v3、reentry、Evidence Projection | `src/code_engine/fulltext/`、`src/code_engine/cli/fulltext_*` |
| Case-to-Atlas | 已冻结 case 包驱动的九阶段状态机、恢复、handoff、同步与验证 | `src/code_engine/orchestration/case_to_atlas.py`、`models.py` |
| 现代构建 / pilot | Builder v4、Quality v2、Experimental V3 Core、linkage、候选比较、provisional review package、dataset | `src/code_engine/orchestration/pilot_{runtime,case,backend,delivery}.py`、`src/code_engine/construction/` |
| System B / Atlas | 展示 projection、账号、项目、分配、annotation、双审、adjudication、Gold、审计 | `src/code_engine/system_b/explorer/explorer_server.py`、`persistence/services/` |

System A 科学文件与 Atlas SQLite 是不同数据域。SQLite 主要保存账号与评审状态；科学产物通过 manifest/hash/handoff 边界交付。staging、active projection、人工审核通过、Gold 冻结是不同操作。

没有发现注册的本仓库 MCP server/tools，也没有统一 Research Run Web API、后台队列 worker、FastAPI 服务。主要 Atlas 为 **Flask**，`system_b_serve_dashboard` / `system_b_serve_kg` 是另有用途的展示服务，不能替代带身份认证的 Atlas。

## 3. 环境与依赖

在 WSL/Linux 项目根目录操作：

```bash
cd /home/vincent/project/conflict-oriented-discovery-engine
conda activate code_env
export PYTHONPATH="$PWD/src"
export PYTHONDONTWRITEBYTECODE=1
python --version
python -m code_engine.cli.run --help
```

本轮实际使用解释器 `/home/vincent/miniconda3/envs/code_env/bin/python`：Python **3.11.15**。该环境已安装本项目 `4.0.0a0`，分发包 **entry_points 为空**；`pyproject.toml` 没有 `[project.scripts]` / console_scripts，因此没有证据支持 `code run`、`code research` 等命令。正式包模块采用 `python -m code_engine...`，没有 `code_engine/__main__.py` 统一入口。

### 安装的真实限制

已有安装方案（未来安装会下载依赖，本轮未执行）：

```bash
conda env create --name code_env -f environment.yml
conda activate code_env
python -m pip install -e .
```

源码前提：`pyproject.toml` 要求 Python >=3.10；`environment.yml` 是包含 Linux/CUDA 和维护机 prefix 的快照；`requirements.txt` 含不可移植的 `file:///home/task_...` 路径。**不能承诺在新机器运行上述命令就能完整安装。** `pyproject.toml` 未声明核心 runtime dependencies；当前 code_env 正是缺 SQLAlchemy/Alembic 的实际例子。Atlas 还需要 Flask 及相关依赖；Node/npm 仅浏览器测试所需。

针对本轮确定缺失的依赖，未来可由操作员在正确环境中安装：

```bash
python -m pip install 'SQLAlchemy>=2.0,<3' 'alembic>=1.13,<2' 'Flask==3.1.2'
python -m code_engine.cli.run_case_to_atlas --help
python -m code_engine.cli.system_b_serve_knowledge_explorer --help
python -m code_engine.cli.atlas_db_migrate --help
```

版本范围来自 `requirements.txt`。安装后必须重新核验，可能继续暴露导入链问题；本轮没有安装或宣称已解决。README 对 sync 循环导入的记录是历史线索；本轮首先观察到的是缺依赖，不把被遮挡的后续错误说成已复现。

### 环境变量与密钥

| 变量 | 用途 / 前提 |
|---|---|
| `L1_PROVIDER`、`MODEL_NAME` | L1 / planner / 全文 provider 配置；多个正式 CLI 只暴露 DeepSeek 选项，不能因模板提到 OpenAI 就假定通用 |
| `DEEPSEEK_API_KEY` | 未来被明确允许的 DeepSeek 调用所需；设置本身不表示授权 |
| `L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES` | 传输控制；部分 CLI 显式参数优先 |
| `FULLTEXT_L1_V2_MAX_TOKENS` | 全文输出 token 预算；历史名称不代表只支持 v2 |
| `L2_ENTITY_CLEANER_PROVIDER`、`L2_ENTITY_CLEANER_MODEL` | 显式启用实体 cleaner 时使用 |
| `NCBI_TOOL`、`NCBI_EMAIL`、`NCBI_API_KEY` | PubMed/PMC 客户端身份；API key 可选，不等于模型 key |
| `ATLAS_DATABASE_URL` | Atlas / Alembic 数据库选择，默认常为 `sqlite:///data/code_atlas.db` |
| `ATLAS_SECRET_KEY` | Atlas 稳定 session secret，需安全保存 |

来源：`.env.example`、`src/code_engine/extraction/client_factory.py`、`validation/external_api_smoke.py`、`alembic/env.py`、各 CLI。部分命令调用简易 dotenv loader，**不是所有入口都会读取 `.env`**。例如 Atlas serve 直接使用进程环境的 `ATLAS_SECRET_KEY`。不要把 `<set-only-when-authorized>` 当成真实 key，也不要把 secret 打印进日志。未来需要临时提供 key 时可在交互式 Bash：

```bash
export L1_PROVIDER=deepseek
export MODEL_NAME=deepseek-flash
read -rsp 'DeepSeek API key: ' DEEPSEEK_API_KEY
export DEEPSEEK_API_KEY
```

本轮未读取真实 `.env` 内容、未验证凭据有效性。

## 4. 启动、停止和健康检查

### System A

System A 是前台 CLI workflow，不是需要先启动的常驻服务。运行命令时建立 run；没有正式 `system-a start/status/stop` daemon 命令（NOT_IMPLEMENTED）。先用 `--help` 检查；需要离线计划时可用：

```bash
python -m code_engine.cli.run \
  --query '研究槲皮素对 HepG2 细胞活力的影响' \
  --dry-run --no-api --no-network --json
```

来源：`src/code_engine/cli/run.py`、`workflow/orchestrator.py`。**dry-run 仍会生成 run 状态、计划和报告文件**，因此本轮没有执行。它不等于正式完成科研，也不交付现代 Core 全链。

### System B（当前环境 BLOCKED_BY_CONFIGURATION）

以下为源码存在的启动方式，需先使帮助入口成功、准备已有有效 projection、已迁移数据库、Owner 账号及导出的 session secret：

```bash
python -m code_engine.cli.system_b_serve_knowledge_explorer \
  --projection-registry system_b_outputs/system_a_sync \
  --host 127.0.0.1 --port 8765 \
  --database-url sqlite:///data/code_atlas.db \
  --require-database --require-auth
```

来源：`cli/system_b_serve_knowledge_explorer.py`；服务实现 `system_b/explorer/explorer_server.py`。这是启动服务，不是只读验证：业务请求可能保存 session、登录状态及 annotation。启动成功应看到 `CODE_ATLAS_READY`；失败有 `CODE_ATLAS_FAILED` 或导入 traceback。本轮未启动。

服务启动后可检查（仅访问本机，不是本轮执行记录）：

```bash
curl --fail http://127.0.0.1:8765/healthz
```

来源：Flask `/healthz` 路由。健康响应不能证明目标 case 已交付、已分配或科学结果正确。数据库检查有真实入口，但本轮帮助即因依赖失败：

```bash
python -m code_engine.cli.atlas_db_check --database-url sqlite:///data/code_atlas.db
```

注意：`atlas_db_check` 不是严格 SQLite read-only 连接。`create_atlas_engine` 会确保目录并 chmod、设置 WAL 等 PRAGMA；错误目标还可能创建空库。因此本轮只执行它的 `--help`，未来也必须先核对真实 DB 路径。

前台启动的服务用 **Ctrl+C** 结束；不要运行猜测的 `systemctl stop code`，仓库没有确认的配套 systemd 运维接口。

## 5. 提交自然语言任务与冻结计划

现代 case 包生成入口：

```bash
python -m code_engine.cli.case_factory \
  --case-id quercetin_hepg2_viability_v1 \
  --query '研究槲皮素对 HepG2 细胞活力的影响。检索相关论文，提取实验条件与结果，对比跨论文证据，分析条件差异并交付审核。' \
  --no-api --no-network --freeze-search-plan
```

来源：`cli/case_factory.py`、`case_factory.py`。输出位于 `configs/generated_cases/quercetin_hepg2_viability_v1/`，包括 `case_profile.json`、`search_plan.frozen.json` 等 manifest/语义产物；重复 case 目录默认拒绝覆盖。此命令**生成包，不启动科研**。无 API 的确定性解析不保证能理解任意中文、生成可执行计划；可返回 `CASE_FACTORY_BLOCKED_SEMANTIC_INTAKE` / `CASE_FACTORY_BLOCKED_DISCOVERY_PLANNING`，不能靠放宽阈值绕过。

未来已授权 planner 联网和付费时，真实参数为 `--api --network`（替换上例 `--no-api --no-network`）；本轮没有执行。planner 不应从任务句子自动推断允许调用 provider 或修改正式 Atlas。

先人工审阅：研究对象、HepG2 系统、活力终点、纳排标准、方向中立检索词、时间边界、domain/profile、是否误把 seed 作为证据。改变问题或冻结计划时使用新的 case/run 身份。

Readiness 命令：

```bash
python -m code_engine.cli.check_case_readiness \
  --case-profile configs/generated_cases/quercetin_hepg2_viability_v1/case_profile.json \
  --search-plan-file configs/generated_cases/quercetin_hepg2_viability_v1/search_plan.frozen.json \
  --external-data-root data/external
```

来源：`cli/check_case_readiness.py`、`validation/readiness.py`。会输出/保存 readiness 报告，不是纯只读 help。本轮未执行；通过 readiness 也不证明真实网络/provider 和科学流程成功。

## 6. 检索、OA 下载和处理容量

常规 workflow 从 PubMed 摘要进入，随后对相关候选进行全文升级。不能把检索命中条数当成成功全文数；有 PMCID 也不保证有合法可下载 OA 资源。

| 控制 | 真实含义 |
|---|---|
| `run --max-papers` / `run_case --max-papers` | 文献获取/筛选规模；不是成功全文数 |
| `fulltext_bridge_replay --fulltext-max-papers` | 全文阶段候选选择及 L1 共享的论文限额，默认 20 |
| `--fulltext-max-sections-per-paper`、`--fulltext-max-chunks-per-paper` | 每篇 L1 深处理范围，默认 12 / 24 |
| `--fulltext-max-chars-per-chunk`、`--fulltext-max-total-chunks` | chunk 字符数 / 总块数，默认 6000 / 200 |
| `run --max-l1-calls-per-prompt`、`--max-l1-input-tokens-per-prompt`、`--l1-budget-usd` | workflow 内部的 L1 预算；不是全链统一费用保证 |

真实 OA 实现：`fulltext/pmc_oa_client.py:check_oa_availability` 检查 OA 记录及资源；`pmc_oa_downloader.py` 处理下载与解析；`fulltext/stage.py` 在 relevance + OA + identity 通过后选择候选，再下载、调用 L1。没有授权绕过 paywall 的入口。

当前 `configs/fulltext/relevance_oa_policy.json` 还将 scientific candidate pool 截断为 **50**（`fulltext/candidate_selection.py:143–149`），没有对应 pool CLI 参数；因此传 499 也不会自动扩大这个候选池。本轮不修改该正式策略。

**499 篇要求目前 PARTIAL**：旧 bridge 可将 `--fulltext-max-papers 499` 作为单阶段候选上界，实际成功数可能少于 499，且与 L1 共用论文限额。多次 replay/重跑没有 Case 级累计成功下载 499 的持久约束，也没有完全独立的下载池和深处理池 CLI。现代 `PilotCorpus` / `run_unlimited_pilot` 反而拒绝非空 `paper_count_limit`。不要为凑数添加无关文献，不把 499 当目标，不把该 pilot 改成单 Case 模式。

## 7. 启动 Research Run：现有最接近的组合

### 已有统一编排源码，但不是已验证的完整产品

```bash
python -m code_engine.cli.run_case_to_atlas --help
```

本轮此命令 exit 1：`ModuleNotFoundError: No module named 'sqlalchemy'`。它要求 `--case-id`，可显式给 profile/plan；**没有 `--query`**。源码九阶段为：base_run、pmcid_repair、fulltext_l1、fulltext_reasoning_trace、fulltext_context_consolidation、reentry、handoff、atlas_sync、verification。

将来修复运行环境后，已存在 case 包的计划命令为：

```bash
python -m code_engine.cli.run_case_to_atlas \
  --case-id quercetin_hepg2_viability_v1 \
  --dry-run --offline --reuse-only --json
```

来源：`cli/run_case_to_atlas.py`、`orchestration/case_to_atlas.py`。本轮未执行；输入不存在时应报 `CASE_PACKAGE_MISSING`。它会检查已有输入和状态，不生成自然语言 case 包。

未来已授权科学运行时，可用真实参数 `--api --network --stop-after reentry --no-atlas-sync --no-publish-handoff` 执行到 reentry；这仍是旧科学路径，不包括现代 Builder/Quality/Core 全链。**不要现在运行**。不加停止/发布禁止参数的默认行为可能写 Atlas DB、更新 active projection；尤其 `handoff` 阶段调用的是会同步的 `publish_completed_scientific_run`，不应误以为停在 handoff 就一定没有 activation。

### 可独立调用的阶段

下面是最接近旧流程的真实模块组合；路径均取自前一步实际返回的产物，不提供临时 Python 串联脚本。均未业务执行。

```bash
# 基础 pipeline + domain rebuild + case bundle；未来联网/付费运行
python -m code_engine.cli.run_case \
  --case-profile configs/generated_cases/quercetin_hepg2_viability_v1/case_profile.json \
  --search-plan-file configs/generated_cases/quercetin_hepg2_viability_v1/search_plan.frozen.json \
  --api --network --output-run-suffix quercetin_hepg2_viability_base_v1

# 身份修复；不加 --network 仅已有缓存
python -m code_engine.cli.repair_fulltext_candidate_pmcids \
  --source-run '<BASE_RUN>' --output-suffix quercetin_hepg2_pmcid_v1

# 全文获取+L1；未来授权后才允许 --network --api
python -m code_engine.cli.fulltext_bridge_replay \
  --case-id quercetin_hepg2_viability_v1 --source-run '<REPAIRED_RUN>' \
  --output-suffix quercetin_hepg2_fulltext_v1 --open-access-required \
  --fulltext-max-papers 499 --fulltext-max-total-chunks 200 --network --api

# 不重新调用全文 L1；会新建 reentry 并自动触发 Evidence Projection
python -m code_engine.cli.fulltext_reentry_replay \
  --case-id quercetin_hepg2_viability_v1 --base-run '<BASE_RUN>' \
  --fulltext-run '<FULLTEXT_RUN>' --output-suffix quercetin_hepg2_reentry_v1

# 文件级 projection handoff + staging，不 activation
python -m code_engine.cli.fulltext_projection_handoff_replay \
  --fulltext-run '<FULLTEXT_RUN>' --reentry-run '<REENTRY_RUN>' \
  --projection-run '<PROJECTION_RUN>' --staging-only
```

源码分别为对应 `src/code_engine/cli/<模块>.py`，完整参数见命令索引。`run_case` 本身可能已做全文确认，上例后续 replay 是独立阶段重建，不应机械重复造成重复付费。使用已有合格结果时直接复用；要获得 reasoning_trace/context_consolidation 的九阶段语义，应使用已修复的编排器，不能宣称上述手动组合与其完全等价。`--fulltext-max-papers 499` **不证明满足 Case 级累计 499 上限，也不证明处理全部候选**。

没有正常单 Case 入口能用这一组合自动切换到现代 Builder v4 / Quality v2 / Experimental Core 和 eligible L4；缺口详见 readiness。

## 8. 进度、日志、错误与费用

没有统一 `research status <id>` 命令或队列控制面（NOT_IMPLEMENTED）。现有状态为文件，以下是普通终端查看方式，不冒充项目 CLI：

```bash
cat '<RUN>/run_state.json'
cat '<RUN>/final_report.md'
cat '<RUN>/artifacts/final_report.json'
cat 'runs/_orchestration/<ORCHESTRATION_ID>/orchestration_state.json'
tail -n 50 'runs/_orchestration/<ORCHESTRATION_ID>/orchestration_events.jsonl'
cat 'runs/_orchestration/<ORCHESTRATION_ID>/final_result.json'
cat '<FULLTEXT_RUN>/artifacts/fulltext_l1_v2_summary.json'
tail -n 30 '<FULLTEXT_RUN>/artifacts/fulltext_l1_v2_execution_records.jsonl'
```

来源：`workflow/models.py`、`workflow/reports.py`、`orchestration/state_store.py`、`fulltext/stage.py` / L1 实现。run_state 有 current_step、failed_step、steps、errors、warnings、api_calls_made、network_calls_made。orchestration state 有 current_stage、attempt、input/output identity；result 有本次及历史调用统计。进程被中断时磁盘状态可能仍是 running，不能据此断言进程仍活着。

费用字段 `l1_estimated_cost_usd` 与 `l1_actual_cost_usd` 来自 workflow；实际值可能为空，估算不是账单。`api_calls` 不是美元。pilot 的 ModelBudget/SQLite ledger 有保守预留与累计用量，但属于另一套入口，不能当作旧编排器全阶段费用总账。核查完整账单需要 provider usage/billing；统一全链成本查询 CLI 是 NOT_IMPLEMENTED。

## 9. 取消、恢复、重跑

- 前台 Ctrl+C 是操作系统进程中断，不是持久队列 cancel 协议。已发送请求不保证被撤销或免收费；不要 kill -9 后手改 state。
- `run` 有 `--resume <RUN>`；必须沿用兼容输入、provider/model 和 schema/cache 身份。示例（未来授权运行）：

```bash
python -m code_engine.cli.run --resume '<RUN>' --execute --api --network --until report --json
```

- `run_case_to_atlas` 默认 resume，提供 `--from-stage`、`--to-stage`、`--stop-after`、可重复的 `--force-stage`。目前入口受依赖阻断。未来恢复前先做 `--dry-run --offline --reuse-only --json`；`--reuse-only` 不能与 `--force-stage` 并用。重新执行有副作用，复用判定依赖 hash，不能用目录存在代替。
- `fulltext_l1_failed_block_recovery`、`fulltext_l1_v2_offline_recovery`、`fulltext_l1_v3_smoke_offline_rehydrate` 都有真实帮助；是特定失败块/历史 raw response 恢复工具，**不是所有 Case 的通用 resume**。按对应 help 和版本前提操作。
- 重跑用新 run/output-suffix；不要使用 `--overwrite` 删除旧证据。没有统一安全 `research cancel/retry` 命令。

## 10. 查看来源、抽取、跨论文分析和最终报告

| 目的 | 文件 / 接口 | 约束 |
|---|---|---|
| 搜索与身份 | 冻结 `search_plan.frozen.json`，run 的 acquisition/PMCID audit | 以 artifacts 索引和阶段 manifest 指向为准 |
| OA / 下载原因 | `l35_fulltext_retrieval_results.jsonl`、`l35_fulltext_oa_resource_diagnostics.jsonl`、`fulltext_availability_summary.json` | 区分候选、OA、attempt、success |
| 文章解析 | 全文目录的 `article_text.json`，位置见 retrieval result | 不把解析成功当科学完整 |
| Fulltext Formal | `l35_fulltext_l1_claims.jsonl`、`fulltext_experiment_observations.jsonl`、`fulltext_l1_v2_summary.json` | 版本不同可能产物不同，先看 manifest |
| 全文消费层 | `fulltext_reentry_summary.json`、reviewable/off-seed relations | 不是 Formal Core 权威 |
| 正式投影 | `projection_manifest.json`、`fulltext_core_projection_summary.json`、`canonical_edge_evidence_families.jsonl` | Evidence Projection 权威边界 |
| 基础报告 | `<RUN>/final_report.md`、`artifacts/final_report.json` | partial report 可以存在；检查 blocked/failed |
| domain bundle | `case_bundle_manifest.json`、`pipeline_stage_summary.json`、`whitebox_case_report.md` | `run_case` / bundle/rebuild 路径 |
| 现代实验 Core | pilot case 中 packet/core、scientific_stage_completion、dataset manifest | provisional ≠ formal；不得把 Quality PASS 当完整 Core |

发布前检查至少包括 `scientific_input_complete == true`、`partial_block_failures == false`、一致性报告 `publication_allowed == true`，以及 handoff 验证成功。没有冲突或缺条件时应保留零结果/不可评估，不人为提升科学资格。

## 11. 交付 Atlas 与 Owner 审核

**文件 staging 不等于在正式 Owner 队列里可审核。** 现有文件式 `system_b_ingest` 接收 `--case-bundle` 和 `--output-root`，建立展示/评审产物，不等于正式 DB assignment。现有 `system_b_import_evaluation_staging` 默认 preview，`--apply` 才写 DB，且明确 `assignments_created=0`；还需要授权用户在 Owner 工作区分配。

```bash
# 默认 preview；要求真实已存在 project 与合法 staging 文件
python -m code_engine.cli.system_b_import_evaluation_staging \
  --staging-root '<PROJECTION>/evaluation_staging' --project-id '<PROJECT_ID>' \
  --database-url sqlite:///data/code_atlas.db
```

该入口本轮帮助被 SQLAlchemy 缺失阻断。其输入只读取 claim/conflict/context 三类 candidate 文件，不是任意 `manual_review_queue.jsonl` 的通用导入器。

源码存在 `system_b_sync_system_a` 及 publish 服务，会写 projection registry，可能写 DB 并更新 active pointers。`--no-refresh-current-projection` 也不等于 staging-only；`--no-database-write` 也不保证不 activation。当前不提供可立即执行的正式 activation 命令：帮助失败，且本轮没有授权变更正式数据。

### Owner 账号与 UI

已有 Owner 登录到 [http://127.0.0.1:8765/login](http://127.0.0.1:8765/login)，使用本人账号密码；首次临时密码按 UI 要求更改。没有默认生产 Owner 密码。

初始化账号的真实入口（会写 DB，本轮未执行，需已有 schema）：

```bash
python -m code_engine.cli.atlas_user_admin create-owner \
  --database-url sqlite:///data/code_atlas.db \
  --username '<OWNER_USERNAME>' --display-name '<OWNER_DISPLAY_NAME>'
```

不传 `--password-env` 时交互式输入并确认，要求密码至少 12 字符。`reset-password --users-file` 修改的是 legacy JSON 用户，不是 DB Owner 的重置命令；DB 重置走已有 Owner 账号管理流程。

正常审核步骤：登录 → Owner 查看项目/评审项 → 为真实 reviewer/adjudicator 分配 → reviewer 查看来源、完整 evidence/条件字段，提交 annotation → 有分歧时 assigned adjudicator 裁决。Owner 的系统治理身份**不意味着可以替任意 reviewer 提交或自动跳过双审**。服务中 `/api/session` 暴露能力和 workspace，写接口要求 CSRF、session 和 assignment。没有正式 annotation/adjudication 终端 CLI；使用 UI，勿手写 SQL。

当前候选 linkage review 新功能仅限显式 authenticated **test fixture staging**：`candidate_review_fixture_staging` 要求 testing + 明确测试 DB，schema 标为 `DRAFT_NOT_APPROVED`。CLI 不暴露开启该开关，普通应用不允许启用；不能将测试成功宣称为生产可审核。人工 ACCEPT、adjudication 和 Gold 仍按原权限边界处理。

## 12. 数据、备份、导出与安全停止

| 保存范围 | 应保留内容 |
|---|---|
| 科学 run | run_state、manifest、artifacts、原始来源、解析文件、provider raw response、cache identity |
| 编排 | `runs/_orchestration/` 请求、状态、event、final result |
| 配置 | frozen case 包、有效配置和版本/hash；secret 单独保护 |
| Atlas | SQLite 及备份 manifest、projection 目录、current/per-case registry、review exports |

真实 DB 命令（当前帮助受依赖阻断，以下仅供未来维护）：

```bash
# 新数据库初始化 / 已有库迁移均有写入，不能当检查命令
python -m code_engine.cli.atlas_db_init --database-url sqlite:///data/code_atlas.db
python -m code_engine.cli.atlas_db_migrate --database-url sqlite:///data/code_atlas.db --revision head

# SQLite 在线 backup + hash manifest；还会向源 DB 写 backup_created 审计记录
python -m code_engine.cli.atlas_db_backup \
  --database-url sqlite:///data/code_atlas.db --output-dir data/backups

# 恢复会替换目标，先停止写入服务；明确确认参数必需
python -m code_engine.cli.atlas_db_restore \
  --database-url sqlite:///data/code_atlas.db \
  --backup-file '<VERIFIED_BACKUP.db>' --confirm-restore
```

`atlas_db_backup` 会先向源数据库写入 backup_created 审计记录，不能当作本轮允许的只读动作。

来源：各 `cli/atlas_db_*.py`、`system_b/persistence/database.py`、`alembic/`；源码 schema head `0010_role_workspaces`，**未读取实际 DB 版本**。不要对运行中的 SQLite 简单复制主文件而忽略 WAL。备份 run/projection/registry 时先停止相关写入，保留一致版本；DB backup 命令不涵盖全文和 projection 文件。

导出入口：`export_case_bundle --final-run ... --case-profile ...` 生成 bundle；`system_b_evaluation_export_paper` 导出评估材料，需真实 DB/project/Gold 前提；现代 `tools/export_pilot_scientific_dataset.py` 另有 manifest/审计边界（见索引）。不存在统一 Case 全资产 backup/export 命令（NOT_IMPLEMENTED）。

安全停止顺序：停止提交新任务 → 等待/中断当前前台执行并保留原状态 → 在 UI 完成保存后 Ctrl+C 停服务 → 使用受支持 backup 并验证 hash → 另备份对应科学文件和 registry。不要清空缓存来假装修复，不自动重发“是否已发送不确定”的付费请求。

## 13. 常见错误与恢复

| 错误 / 现象 | 判断和下一步 |
|---|---|
| `No module named sqlalchemy` | 本轮实际故障；激活正确解释器，未来安装 requirements 声明的依赖后重跑 help；不修改源码绕过 |
| `cannot import name command from alembic` | 本轮实际故障；当前仅仓库同名 namespace、未安装可用 Alembic，先修环境 |
| sync 循环导入 | 旧文档有记录；本轮缺依赖先发生，后续仍须重新验证，不能承诺安装即修复 |
| `CASE_PACKAGE_MISSING` | 先用 case_factory 生成并审阅 case 包，给真实 profile/plan |
| semantic intake / discovery planning blocked | 审阅问题与解析产物；不增加 `--allow-degraded-intake` 伪造就绪 |
| 非 OA / 无资源 / PMID-PMCID 不一致 | 保留 skip reason；不绕过身份和 OA gate |
| 401、限流、超时 | 查对应 provider 记录，分清发送未知与确定未发送；重试前确认预算与 cache |
| L1 parse/schema/anchor failure | 保留 raw response 与 execution record，按兼容 recovery 工具处理，不删除失败记录 |
| 有 report 但 partial/blocked | 不属于科研完成；逐项看 state、summary 和 publication gate |
| staging 存在但 UI 没出现 | 核对导入目标、active projection、project/namespace、assignment；文件队列不是已导入 DB |
| 403 / CSRF / assignment_required | 使用有权限账号和已分配项目，刷新 session；不放宽权限 |
| annotation stale revision / 409 | 重新加载最新 revision 后人工合并；不强制覆盖 |
| DB schema 非 head | 先备份，未来在明确目标做 migration；本轮不执行 |
| 499 篇参数不能表达全链上限 | 当前产品缺口；停止在容量边界，不用多个 run 拼接绕过 |

## 14. 推荐的日常使用边界

目前按“冻结 case → 审阅计划/readiness → 使用现有阶段 CLI → 检查科学完整性 → staging → 有权限的人工审核”使用。需要完整现代单 Case 自动流程时，应明确标为 **尚不可用**，等待统一入口与交付连接完成后再作为标准操作；不再每次让 Codex 临时编写脚本假装产品已存在。

本轮只验证了帮助/元数据并阅读源码与测试；没有用离线 fixture、旧案例或可生成目录来冒充槲皮素 Case 的真实成功运行。
