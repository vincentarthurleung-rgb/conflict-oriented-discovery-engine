# 单 Case 最少操作手册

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
