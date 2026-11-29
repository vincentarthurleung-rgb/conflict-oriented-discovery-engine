# Unified Research CLI 产品化集成报告

日期：2026-11-15（Asia/Shanghai）

验收状态：**UNIFIED_RESEARCH_CLI_PARTIAL_WITH_BLOCKERS**

## 2026-11-17 续接工程结果

本次继续开发仍保持 **UNIFIED_RESEARCH_CLI_PARTIAL_WITH_BLOCKERS**，没有执行真实 Case 01 或付费模型调用。

### 修复与新增

1. 修复冻结语义连接：case_factory 导出的 SemanticIntakeResult 与 PilotCaseExecutor 接收的 ResearchIntakeResult 不同。query/intake.py 提取既有转换为 research_intake_from_semantic，原 parse_research_intake 复用它。research/adapters.py 校验 planning checkpoint、原始文件/hash 与原问题，生成 scientific_intake.json 和 scientific_intake_binding.json，并把精确 pin 交给现有 frozen_intake。转换不再次解析自然语言、不发送模型请求，不改写原规划文件或历史调用数。
2. 新增 scientific_intake_binding 阶段事件。原始或派生产物字节漂移、问题不匹配时停止，不静默退回降级解析。恢复在新 run 内生成新绑定，旧封存输出保持不变。
3. configure --enable-source-linkage 显式纳入原 source_grounded_linkage 模型阶段。预算模型项、价格、dispatch 和批准 hash 均包括该阶段；默认/旧配置不增加请求。复用 ExistingStagesBackend、prepare_stage、conditional_linkage_request 和 assess_stage，原 V3 lineage / factor / measurement / Results 证据前置门控不变。候选评估不会 materialize 正式链接、授予 trusted grounding 或提高 Core 科学资格。
4. 新增 research/reporting.py：report.json 的 evidence_inventory 和 report.md 汇集实际 Core 的实验、干预、测量、原文结果和 provenance，绑定对应产物/hash，显示原覆盖统计与比较阻断。逐字段复制已有记录，不新造结论。Atlas 既有开发报告接口可显示该附加字段；旧封存报告不重算、不迁移。
5. 扩充离线集成：在真实 CLI 中用非空、明确标记为工程 fixture 的 provider 响应，实际经过 V3 hydration、Core assembly/handoff、可选 linkage 候选请求与评估。候选响应为零 proposals，不能把它视为科学成功。

### 续接验证的解释边界

- 原始和派生语义/hash/问题漂移、无额外模型调用、语义/领域路由保留均有断言。
- 非空 V3 测试核对生成 Core、原文证据、报告字段与原产物完全一致；L3/L4 仍为 BLOCKED。
- Core 的结构性 machine_reusable 不等同正式 scientific admission。测试保留真实结构诊断，不为了预设失败结果修改它。报告逐记录写 NOT_GRANTED_BY_REPORT，完整正式科学执行仍为 false。
- 可选 linkage 通过原模型预算/请求缓存发送软件 transport 请求，并由原评估器返回 zero_accepted_candidates、materialized_links=0、scientific_authorization=false。
- 这不是完整真实科研验收；B3 逐条来源适用性评估和 B4 语义比较输入的自主生成仍缺连接。元数据 title/abstract 词项筛查不能代替它们。泛化的权威 L2.5/L3/L4 接线和已有权限/政策前置条件仍是阻断。
- 本次不更改生产 schema、registry、Gold 或评审权限，不运行真实网络或模型研究。回滚本次增量应撤回 query/intake.py 的转换提取、research adapter/runner/reporting 和 configure 可选项及对应测试/文档 hunk；不要整文件覆盖之前的工作区修改。

最新选定回归实际返回 **162 passed in 112.40s (0:01:52)**，退出码 0。包含原 8 个测试文件，以及 llm_research_intake、semantic_intake_fallback/llm_first/models、workflow_semantic_intake_integration、case_factory_semantic_robustness，共 14 个文件；不是全仓库测试全部通过的声明。原始结果和完整命令保存在 [verification/UNIFIED_RESEARCH_CLI_CONTINUATION_TESTS.txt](verification/UNIFIED_RESEARCH_CLI_CONTINUATION_TESTS.txt)。

六个模块 case_factory / run / run_case_to_atlas / system_b_sync_system_a / system_b_serve_knowledge_explorer / research 的 --help 再次全部退出 0；configure --help 包含新参数。本次回归前后 8 个选定保护路径 hash/存在性无变化：生产 Atlas DB/WAL/SHM、schema registry、用户既有 Builder bridge/source quote localization、Gold/adjudication 服务。这不是整个 runs/data 的全量审计。

下方 137 项为此前基线，不作为本次最新计数。


本轮已经实现可运行的统一 CLI、单 Case 现代组件 adapter、持久下载/费用/状态控制及隔离 Atlas 开发审核，并完成下述离线测试。**正式通用 L2.5/L3/L4 科学接线、Core/linkage 的真实科学资格及真实 Pilot 仍有阻断，不能宣布完整产品化验收。**

本机环境切换造成的中断已经恢复。原工作区和未提交修改仍在，最后新增的执行器预算隔离检查已补测。本报告更新了中断交接中的“尚未重测/尚未完成报告”状态。

## 1. 交付物与操作入口

| 交付 | 文件 / 入口 |
|---|---|
| 正式 CLI | src/code_engine/cli/research.py；python -m code_engine.cli.research；code-research |
| 单 Case 控制与状态 | src/code_engine/research/{storage,runner}.py |
| 下载与现代科学 adapter | src/code_engine/research/adapters.py |
| 请求预算、独立批准、精确规划缓存 | src/code_engine/research/budget.py |
| 显式外部 transport 回放 | src/code_engine/research/transports.py |
| Atlas 开发审核 | system_b/persistence/services/research_review_service.py；system_b/explorer/research_review.py |
| 离线合同测试 | tests/test_unified_research_cli.py |
| 普通用户最少命令 | [ONE_CASE_QUICKSTART.md](ONE_CASE_QUICKSTART.md) |
| 更新的完整手册 | [OPERATIONS_MANUAL.md](OPERATIONS_MANUAL.md) |
| 真实参数索引 | [CLI_COMMAND_INDEX.md](CLI_COMMAND_INDEX.md) |
| 分阶段可用性 | [END_TO_END_READINESS.md](END_TO_END_READINESS.md) |
| 测试原始结果 | [verification/UNIFIED_RESEARCH_CLI_OFFLINE_TESTS.txt](verification/UNIFIED_RESEARCH_CLI_OFFLINE_TESTS.txt) |
| Case 01 准备参数 | configs/research_cases/CASE01_QUERCETIN_HEPG2_VIABILITY.json |

各子命令均有实际实现：plan、run、status、logs、resume、cancel、report、review、readiness、configure、authorize、init-review。参数和副作用以当前 --help / 命令索引为准，不存在临时 Python 脚本串联步骤。

```bash
cd /home/vincent/project/conflict-oriented-discovery-engine
source .venv-research313/bin/activate
python -m code_engine.cli.research --help
```

## 2. P0 环境修复

- 原 code_env 没有安装/卸载依赖；先在 .venv-research（Python 3.11.15、system-site-packages）补齐 SQLAlchemy、Alembic、pytest。
- 补齐依赖后真实复现 sync 的循环导入；在 integration/__init__.py 将 publish 服务改为调用时导入，修复 adapter → integration → sync 循环。
- 没有永久 monkeypatch、空模块或修改 sys.modules 伪造成功。
- 进一步发现现有获取控制器冻结了 Python 3.13.12 和 stdlib 路径/hash，因此创建 .venv-research313，复用原匹配解释器，并在该隔离环境完成完整离线链测试。
- pyproject.toml 已声明核心依赖、dev extra 和 code-research；requirements.txt 改为便携安装入口；environment.yml 补齐 Atlas 依赖；environment.research.yml 提供轻量方案；requirements-research.lock 固定此次实际直接/传递依赖版本。
- Python 3.13 环境 pip check 实际返回 No broken requirements found。
- 依赖安装访问过包源。没有科研联网或模型请求；部分包通过 Python 3.11 的 pip 下载匹配 3.13 wheel 后离线安装，以避开该机 3.13 包源 TLS 故障，未放宽证书校验。

重新验证以下入口 import / --help 均 exit 0：

```text
case_factory
run
run_case_to_atlas
system_b_sync_system_a
system_b_serve_knowledge_explorer
research
```

research 的 12 个子命令及已安装 code-research 的帮助也已实际验证。

**可移植性限制没有被掩盖：** 满足 Python 版本和 pip 依赖不等于在任意机器通过获取控制器的冻结身份。当前 readiness/execute 会在不匹配 runtime 时先阻断，不先付费再等获取失败。

## 3. 真实编排及科学边界

新控制面复用现有 case_factory、PilotCorpus、PartitionedNCBIClient、ProspectiveSourceAcquirer、PilotCaseExecutor 和 ExistingStagesBackend，不重写科学引擎。

实际现代路径是：问题 → case_factory 计划/冻结 → 官方元数据分页/相关性 → 原 OA/license/身份/正文/JATS gate → 现有 Builder v4 → Quality v2 → V3 抽取/hydration/Core adapter → 现有 normalization/provisional 消费 → 报告/开发审核。V3 属于此现代路径的抽取模块；尚未把旧 run 的独立 L1 再拼成“目标图上所有阶段已逐个完成”的故事。

十 Case pilot 的原 runtime、十个冻结问题要求、无论文数量上限合同及 owner_approval 没有取消。新单 Case 使用独立 development_research_run scope 和 ResearchBudget；共享执行器再次检查预算 scope 和 case_id，拒绝误复用 pilot 预算。

没有修改 Builder/Quality/Core/L2/L3/L4 正式科学准入规则。没有自动签发 trusted grounding、Human Gold 或 formal scientific admission。Evidence Projection 未被改名当成 Experimental Core。

**当前 eligible_L3 / eligible_L4 在新报告中明确 BLOCKED。** 其通用权威输入 adapter 尚未完成；不是“上游材料齐了就自动正式执行”的已验收功能。现有 B4 语义比较消费器也不代表已能自主生成任意新 Case 的 source-grounded 比较输入。

离线集成中的 V3 空观察响应被真实模块消费，没有合格 Core。后续正式阶段停止，保留原始请求/响应、provisional/缺失信息和开发审核材料；这项测试没有证明真实生物学事实、Core 有效性或跨论文科学结论。

## 4. 持久额度、预算与恢复

### 下载

- Case 账本在下载前以 SQLite 事务做 identity-alias 绑定和额度预留。
- PMID/PMCID/规范 DOI 别名复用，冲突阻断。
- 成功全文最多 499，可设置更小值；跨 run/恢复累计，不是 page size。
- RESERVED / UNKNOWN 保守占用额度，正文/hash 验证后才结算 AVAILABLE。
- 非 OA、失败、无法确认的来源保留记录，不假装成功、不为数量引入无关论文。
- max-deep-papers 是独立 per-run 模型工作容量，不用下载数冒充模型处理数。
- 新路径不受旧固定候选池 50 / 共用 max_papers 架构约束；旧 selector 策略没有被改掉。新路径有独立元数据相关性门及原始 OA/source gate。
- 离线回放 inventory 不得被当作真实在线获取结果混用。

### 费用与批准

ResearchBudget 复用 ModelBudget 的事务预留和结算。新增 Case 绑定、单请求预留上限、max dispatch、UNKNOWN 阻断与独立批准 scope；保留 token/attempt 上限、模型/价格身份和 proof hash。

configure 只生成请求配置；authorize 是单独显式批准操作。CLI 金额不自动授权，旧 pilot/FMNT 批准、pilot funding tranche 不可注入新 Case。

精确 provider 请求/响应按身份缓存，模型/输入/配置变更不静默混用。DISPATCHED/UNVERIFIABLE_SPEND 保留预留，不因 resume 重发。预算或发送未知时报告真实阻断，不输出零费用误导用户。fixture accounting 明确标记不是真实消费。

价格 proof 由操作员提供并核实；软件校验绑定与格式，不独立认证供应商报价。未发实际付费请求，因此本轮没有真实 API 账单验收。

### 状态与取消

每 Case 可有多个唯一 run，request/hash 固定，阶段事件链保存实际执行记录。恢复校验有效计划 checkpoint 和精确模型 cache，新建 continuation，原封存结果不覆盖。

cancel 写安全停止请求，不能保证撤回已发送调用。尚未实现 UNKNOWN 人工对账解除、受控预算扩容或全资产一致性快照命令；遇到这些情况保持阻断，不通过删 DB/改 state 恢复。

## 5. System B 真正的开发审核交付

- init-review 只对全新明确路径迁移既有 schema，创建 Owner、DEVELOPMENT_RESEARCH_RUN marker 和空开发展示目录；拒绝已存在数据库。
- 没有新增生产数据库迁移版本，没有迁移现有生产库。
- review --deliver 在打开 engine 前验证隔离 marker，随后在库中验证 scope/无 production 项目，创建 ReviewItem、活动 test 项目、明确 Owner assignment 和 audit。
- 不调用旧 handoff 的隐含 publish/sync，不更新 active/current projection。
- 复用已有登录/session。新 UI 显示真实问题、计划、来源/筛选/下载、科学阶段、证据/原始 artifact、费用、阻断和报告。
- Owner 可对规划、相关性、事实、对照、剂量、时间、测量、方向、跨论文可比性和证据支持做四级判断，附备注并选择实际来源。
- 所有交付 artifact hash 和报告封存 hash 校验；评分绑定报告与来源 hash。
- 写入检查 Owner、活动项目、assignment、CSRF 和 expected revision；保留 AnnotationEvent 完整历史与 AuditEvent，冲突返回 409。
- 分数只属于 DEVELOPMENT_ASSESSMENT，human_gold=false / scientific_authorization=false / trusted_grounding=false。
- 使用 test namespace；Gold readiness 不通过，没有生成 GoldRecord，也不放宽正式 reviewer/adjudicator 的权限。

测试包含实际 CLI 产生的报告 → 显式 review --deliver → 隔离 Atlas → 登录 Owner → 读取报告的路径。评分保存、冲突、历史、CSRF 与 Gold 隔离另有 HTTP 集成断言。

UI JavaScript 语法已检查；本轮没有完成真实浏览器的视觉及交互端到端验收，不将 Flask HTTP 测试冒充浏览器测试。

## 6. 此前离线测试基线（2026-11-15）

最终完整选定回归：

```bash
.venv-research313/bin/python -B -m pytest -q --tb=short -p no:cacheprovider \
  tests/test_unified_research_cli.py \
  tests/test_case_to_atlas_orchestration.py \
  tests/test_builder_quality_bridge.py \
  tests/test_builder_quality_bridge_v2.py \
  tests/test_pilot_unlimited_integration.py \
  tests/test_atlas_candidate_review_staging.py \
  tests/test_cli_run_resume.py \
  tests/test_pilot_linkage_integration.py
```

真实输出：

```text
137 passed in 61.46s (0:01:01)
```

退出码 0，进程未被 timeout/信号终止。最后一条“共享执行器拒绝 pilot 预算用于单 Case”的检查包含在本次 137 项中，另曾单独通过。

验证内容：

- 自然语言计划与 frozen plan hash。
- 真实获取合同、OA/JATS/来源验证及元数据去重。
- 非 OA / 不相关来源在下载/科学模型处理之前阻断。
- 499 成功额度跨重开与并发预留；这是软件合同测试，不是真实下载 499 篇。
- 独立深处理参数、Builder/Quality/V3 实际模块流转、空 Core 后正式阶段停止。
- 预算超限、token/dispatch 控制、scope 拒绝、UNKNOWN 不重发。
- 取消/版本化恢复、封存篡改检测和精确响应 cache 复用。
- 实际报告到隔离 Atlas 的交付与读取。
- Owner 登录、CSRF、assignment、评分历史、409、来源绑定、Gold 隔离及生产目标拒绝。
- 既有 CaseToAtlas、Builder/Quality、pilot、candidate staging、resume/linkage 回归。

新测试只替换外部网络/HTTP/模型 transport，未替换科学处理模块或预填成功 stage。既有回归套件中的 FakeOrchestrator/fixture 保持原有用途，不视为真实科研验证。

**这是选定的 137 项离线回归，不是全仓库测试套件全部通过的声明。** 当前剩余失败是产品/科学接线阻断，不是这 137 项中的未通过测试。

## 7. 生产及历史数据影响

最终测试前后对 21 个选定保护路径做 hash/存在性比较，变化为零。范围包括：

- data/code_atlas.db 及对应 WAL/SHM 路径。
- 选定历史证据/source、packet、Core、review、冻结请求合同。
- normalization registry。
- 部分用户已有未提交科学/Atlas 文件：Builder bridge、source quote localization、schema registry、UI、adjudication、Gold 服务。

这证明这些选定路径在该轮测试期间未变；**不扩展为整个 runs/data 的全量 hash 审计**。未执行生产迁移/restore/activation、未下载真实论文、未发送 DeepSeek/OpenAI 等新付费科研请求。

创建的数据库是 /tmp 测试目录中的隔离库；Case 01 只创建离线准备产物。原 code_env 和原生产账号/权限未改。

## 8. Case 01 与未来真实运行

Case：CASE01_QUERCETIN_HEPG2_VIABILITY。

原始输入及参数已保留。准备 run：
`20261115T143400_8e5b8c23f3de`。

实际 readiness：BLOCKED，包含 AUTHORIZATION_REQUIRED、MODEL_EXECUTION_DISABLED、NETWORK_DISABLED、OFFLINE_ONLY、DEEPSEEK_CREDENTIAL_MISSING、FROZEN_PLAN_NOT_READY。

这不是“真实 Pilot 已通过”。没有手选固定论文列表，没有复用历史十 Case manifest，没有为达到数量纳入无关文献。

未来实际命令、需填参数和独立授权顺序详见 Quickstart。恢复本机后可直接查看：

```bash
python -m code_engine.cli.research status --case-id CASE01_QUERCETIN_HEPG2_VIABILITY
python -m code_engine.cli.research readiness --case-id CASE01_QUERCETIN_HEPG2_VIABILITY
```

这些检查本身不发网络/模型请求。

## 9. 剩余阻断及不能承诺的内容

| 阻断 | 影响 |
|---|---|
| 通用权威 context/Core → L2.5/L3/L4 adapter 未完成 | 当前不提供任意新 Case 的正式科学全链成功承诺 |
| B4 语义比较输入缺自主生成连接 | 不用人工预填结论或 lexical/shadow 诊断代替 |
| Core/linkage 资格不足 | 保留上游真实 provisional 数据供开发审核，后续正式步骤停止 |
| runtime/stdlib 和仓库冻结合同绑定 | 新机器/新 prefix 不保证安装后可执行获取 |
| 元数据词项相关性较保守 | 同义表达、仅全文报告条件的文献可能 unresolved/漏召回，需真实研究验收评估 |
| UNKNOWN 对账 / 预算扩容 / 一致性 backup CLI 未实现 | 保持安全阻断，不能手改 ledger 继续 |
| 尚无真实科研/真实 provider usage 验收 | 需要今后单独批准；本轮不执行 |
| UI 仅 HTTP/脚本语法验收 | 尚未宣称浏览器完整交互和视觉验收通过 |

## 10. 源码变更与回滚说明

工作区最初已有用户修改，尤其 Builder bridge/source quote、schema registry、Atlas UI、review/adjudication/Gold 服务和 candidate draft staging。未使用 git reset/clean，未提交、push 或覆盖这些修改。共享 Atlas 文件上只追加本轮开发审核集成点。

本轮共享模块修改主要是：
- 延迟 publish 导入，解除循环。
- 保留 ModelBudget 默认 pilot scope，新增子类使用点。
- 新 development research 模式的 scope/Case/预算隔离检查。
- 配对工作容量与未处理计数。
- Explorer 路由挂接及正式 annotation 对开发类型的拒绝。

没有修改原 Builder、Quality、Core、正式 L3/L4 科学准入规则；没有修改原十 Case runtime 要求。

安全回滚：

1. 先停止研究执行和本机开发 Atlas 服务；保留 UNKNOWN 账本和原请求/响应。
2. 保存当前 git diff、所有新增源码/测试/文档，以及用户原有未提交修改的副本。git diff 不含未跟踪文件，不能只保存 diff 就删除新文件。
3. 需要撤回集成时逐个撤回上述明确的本轮 hunk，移除新 CLI/package/路由注册和依赖入口；共享文件不能整体 git restore，否则会丢用户原有修改。
4. 原 code_env 未改，可停用隔离 .venv 环境；不要为了回滚删除科学 ledger/cache/run。
5. 没有生产 schema 或 active projection 变更，因此无需生产 downgrade、restore 或 registry 回滚；不要执行它们。
6. 新开发审核 DB 与研究产物独立保留；若以后确实要删除，先明确确认其中没有需要保留的评判和请求证据。

本轮最终保持 **UNIFIED_RESEARCH_CLI_PARTIAL_WITH_BLOCKERS**。工程和离线验收已按上述范围完成，真实 Case 01、生产迁移和正式发布均未自动执行。
