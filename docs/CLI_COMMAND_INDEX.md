# Unified Research CLI 当前命令索引增补

## 2026-11-17 续接更新

- configure 新增 --enable-source-linkage：默认不启用；只有新配置包含 source_grounded_linkage 模型项且另行批准后，执行器才可调用既有候选模型阶段。仍需真实 V3 lineage、组件和原文证据通过原 preflight；输出只做 provisional 候选评估，materialized_links=0，不授予 trusted grounding 或正式 Core/L3/L4 权威。旧配置/批准不自动增加请求。
- 修复 case_factory 的 SemanticIntakeResult 到科学执行器 ResearchIntakeResult 的连接：复用现有转换逻辑，校验冻结计划 checkpoint、原始语义/hash 和研究问题；生成 scientific_intake.json / scientific_intake_binding.json，并记录 scientific_intake_binding 事件。转换不发送模型请求，历史调用数保留为历史记录。
- 新报告增加 evidence_inventory：逐项复制实际 Core 中的实验、干预、测量、结果和原文证据，附产物/hash、覆盖统计与比较阻断；不推导新的结论或科学资格。report.md 和隔离 Atlas 报告可查看这些记录。旧封存报告不自动改写。
- 补充非空 V3 外部响应的真实模块集成测试；不是只用空观察响应验证。仍然没有独立科学资格，也没有真实科研运行。
- B3 逐条 source-grounded applicability 输入也缺自主生成连接，B4 不能直接用元数据相关性代替该前提。正式 L2.5/L3/L4 的原资格/权限阻断保留。
- 当前仍为 UNIFIED_RESEARCH_CLI_PARTIAL_WITH_BLOCKERS。最新测试结果见集成报告。


日期：2026-11-15。以下为本轮集成后的真实入口；后文原始 68 模块索引保留为历史审计，不能把旧依赖/console_script 结论当作当前结果。

## 安装与验证

当前隔离环境 `.venv-research313`，Python 3.13.12；`pyproject.toml` 正式注册 `code-research = code_engine.cli.research:main`。`python -m code_engine.cli.research --help`、console script 及以下 12 个子命令的 `--help` 均实际 exit 0。依赖链循环导入已在 integration/__init__.py 用延迟函数导入修复。case_factory、run、run_case_to_atlas、system_b_sync_system_a、system_b_serve_knowledge_explorer 在隔离环境均实际 import/help 成功。

AVAILABLE_AND_VERIFIED 在本节仍只表示帮助/指定离线合同通过，不表示真实科研通过。科学/网络/付费/生产权限由独立门控控制；完整科研验收状态是 UNIFIED_RESEARCH_CLI_PARTIAL_WITH_BLOCKERS。完整操作见 [ONE_CASE_QUICKSTART.md](ONE_CASE_QUICKSTART.md)。

## `research plan`

- **Command**：`python -m code_engine.cli.research plan`（等价 `code-research plan`）
- **Purpose**：保存自然语言问题、case_factory 冻结计划和实际规划门控；允许明确标为 degraded/BLOCKED；有独立授权与开关才调用规划模型。
- **Required arguments**：`--query`、`--case-id`；业务条件必填以运行错误和下表为准。
- **Optional arguments**：`--root`、`--max-downloads`、`--max-deep-papers`、`--max-pairs`、`--model-budget-usd`、`--execution-config`、`--offline`、`--dry-run`、`--api`、`--network`、`--no-api`、`--no-network`、`--offline-recording`。
- **Relevant environment variables**：真实模型路径读取 DEEPSEEK_API_KEY；NCBI 客户端按原配置读取 NCBI_*；模型/定价以显式执行配置为准，不靠密钥存在推断授权。
- **Source file**：[src/code_engine/cli/research.py](../src/code_engine/cli/research.py)，执行服务为 [research/runner.py](../src/code_engine/research/runner.py)、storage.py、budget.py、adapters.py；Atlas 为 research_review_service.py / explorer/research_review.py。
- **Verification method**：实际 `plan --help` exit 0；离线集成/权限/账本测试详见 RESEARCH_CLI_INTEGRATION_REPORT.md；真实付费与研究未执行。
- **Execution side effects**：写 request/state/events、case_factory 包与报告；--api --network 且已批准时可能付费。
- **Availability status**：**AVAILABLE_AND_VERIFIED**（帮助；业务前提独立）。

| 参数 | 必填 | 默认 | choices / 说明 |
|---|---|---|---|
| `--query` | true | `None` | 见 parser 类型及子命令语义 |
| `--case-id` | true | `None` | 见 parser 类型及子命令语义 |
| `--root` | false | `research_runs` | 见 parser 类型及子命令语义 |
| `--max-downloads` | false | `499` | Case-wide cumulative deduplicated success cap, 1..499 |
| `--max-deep-papers` | false | `20` | Independent per-run model paper capacity |
| `--max-pairs` | false | `100` | 见 parser 类型及子命令语义 |
| `--model-budget-usd` | false | `0` | Requested cap, NOT permission to spend |
| `--execution-config` | false | `None` | Case-bound model/pricing/authorization configuration |
| `--offline` | false | `False` | 见 parser 类型及子命令语义 |
| `--dry-run` | false | `False` | 见 parser 类型及子命令语义 |
| `--api` | false | `False` | 见 parser 类型及子命令语义 |
| `--network` | false | `False` | 见 parser 类型及子命令语义 |
| `--no-api` | false | `False` | 见 parser 类型及子命令语义 |
| `--no-network` | false | `False` | 见 parser 类型及子命令语义 |
| `--offline-recording` | false | `None` | Replay external HTTP/model bytes only; requires --offline |

## `research run`

- **Command**：`python -m code_engine.cli.research run`（等价 `code-research run`）
- **Purpose**：建立版本化单 Case run，执行受预算/额度保护的现有获取与现代科学组件；不调用生产 sync。
- **Required arguments**：`--query`、`--case-id`；业务条件必填以运行错误和下表为准。
- **Optional arguments**：`--root`、`--max-downloads`、`--max-deep-papers`、`--max-pairs`、`--model-budget-usd`、`--execution-config`、`--offline`、`--dry-run`、`--api`、`--network`、`--no-api`、`--no-network`、`--offline-recording`。
- **Relevant environment variables**：真实模型路径读取 DEEPSEEK_API_KEY；NCBI 客户端按原配置读取 NCBI_*；模型/定价以显式执行配置为准，不靠密钥存在推断授权。
- **Source file**：[src/code_engine/cli/research.py](../src/code_engine/cli/research.py)，执行服务为 [research/runner.py](../src/code_engine/research/runner.py)、storage.py、budget.py、adapters.py；Atlas 为 research_review_service.py / explorer/research_review.py。
- **Verification method**：实际 `run --help` exit 0；离线集成/权限/账本测试详见 RESEARCH_CLI_INTEGRATION_REPORT.md；真实付费与研究未执行。
- **Execution side effects**：写研究专用 run/cache/ledger，获准后可网络/付费；不会写正式 Atlas DB 或 active registry。
- **Availability status**：**AVAILABLE_AND_VERIFIED**（帮助；业务前提独立）。

| 参数 | 必填 | 默认 | choices / 说明 |
|---|---|---|---|
| `--query` | true | `None` | 见 parser 类型及子命令语义 |
| `--case-id` | true | `None` | 见 parser 类型及子命令语义 |
| `--root` | false | `research_runs` | 见 parser 类型及子命令语义 |
| `--max-downloads` | false | `499` | Case-wide cumulative deduplicated success cap, 1..499 |
| `--max-deep-papers` | false | `20` | Independent per-run model paper capacity |
| `--max-pairs` | false | `100` | 见 parser 类型及子命令语义 |
| `--model-budget-usd` | false | `0` | Requested cap, NOT permission to spend |
| `--execution-config` | false | `None` | Case-bound model/pricing/authorization configuration |
| `--offline` | false | `False` | 见 parser 类型及子命令语义 |
| `--dry-run` | false | `False` | 见 parser 类型及子命令语义 |
| `--api` | false | `False` | 见 parser 类型及子命令语义 |
| `--network` | false | `False` | 见 parser 类型及子命令语义 |
| `--no-api` | false | `False` | 见 parser 类型及子命令语义 |
| `--no-network` | false | `False` | 见 parser 类型及子命令语义 |
| `--offline-recording` | false | `None` | Replay external HTTP/model bytes only; requires --offline |

## `research status`

- **Command**：`python -m code_engine.cli.research status`（等价 `code-research status`）
- **Purpose**：读取实际 run 状态、取消请求与已有 Case 下载/费用账本。
- **Required arguments**：`--case-id`；业务条件必填以运行错误和下表为准。
- **Optional arguments**：`--root`、`--run-id`。
- **Relevant environment variables**：无本命令专属密钥；不会访问真实 .env 内容。
- **Source file**：[src/code_engine/cli/research.py](../src/code_engine/cli/research.py)，执行服务为 [research/runner.py](../src/code_engine/research/runner.py)、storage.py、budget.py、adapters.py；Atlas 为 research_review_service.py / explorer/research_review.py。
- **Verification method**：实际 `status --help` exit 0；离线集成/权限/账本测试详见 RESEARCH_CLI_INTEGRATION_REPORT.md；真实付费与研究未执行。
- **Execution side effects**：只读研究目录/现有账本，不创建 DB。
- **Availability status**：**AVAILABLE_AND_VERIFIED**（帮助；业务前提独立）。

| 参数 | 必填 | 默认 | choices / 说明 |
|---|---|---|---|
| `--root` | false | `research_runs` | 见 parser 类型及子命令语义 |
| `--case-id` | true | `None` | 见 parser 类型及子命令语义 |
| `--run-id` | false | `None` | Defaults to most recent run |

## `research logs`

- **Command**：`python -m code_engine.cli.research logs`（等价 `code-research logs`）
- **Purpose**：查看真实链式阶段事件。
- **Required arguments**：`--case-id`；业务条件必填以运行错误和下表为准。
- **Optional arguments**：`--root`、`--run-id`、`--tail`。
- **Relevant environment variables**：无本命令专属密钥；不会访问真实 .env 内容。
- **Source file**：[src/code_engine/cli/research.py](../src/code_engine/cli/research.py)，执行服务为 [research/runner.py](../src/code_engine/research/runner.py)、storage.py、budget.py、adapters.py；Atlas 为 research_review_service.py / explorer/research_review.py。
- **Verification method**：实际 `logs --help` exit 0；离线集成/权限/账本测试详见 RESEARCH_CLI_INTEGRATION_REPORT.md；真实付费与研究未执行。
- **Execution side effects**：只读事件文件。
- **Availability status**：**AVAILABLE_AND_VERIFIED**（帮助；业务前提独立）。

| 参数 | 必填 | 默认 | choices / 说明 |
|---|---|---|---|
| `--root` | false | `research_runs` | 见 parser 类型及子命令语义 |
| `--case-id` | true | `None` | 见 parser 类型及子命令语义 |
| `--run-id` | false | `None` | Defaults to most recent run |
| `--tail` | false | `50` | 见 parser 类型及子命令语义 |

## `research resume`

- **Command**：`python -m code_engine.cli.research resume`（等价 `code-research resume`）
- **Purpose**：验证 checkpoint，创建 continuation run，复用精确请求 cache；原封存结果不改。
- **Required arguments**：`--case-id`；业务条件必填以运行错误和下表为准。
- **Optional arguments**：`--root`、`--run-id`。
- **Relevant environment variables**：真实模型路径读取 DEEPSEEK_API_KEY；NCBI 客户端按原配置读取 NCBI_*；模型/定价以显式执行配置为准，不靠密钥存在推断授权。
- **Source file**：[src/code_engine/cli/research.py](../src/code_engine/cli/research.py)，执行服务为 [research/runner.py](../src/code_engine/research/runner.py)、storage.py、budget.py、adapters.py；Atlas 为 research_review_service.py / explorer/research_review.py。
- **Verification method**：实际 `resume --help` exit 0；离线集成/权限/账本测试详见 RESEARCH_CLI_INTEGRATION_REPORT.md；真实付费与研究未执行。
- **Execution side effects**：新增 continuation；按沿用许可与账本可能执行请求；UNKNOWN 不自动重发。
- **Availability status**：**AVAILABLE_AND_VERIFIED**（帮助；业务前提独立）。

| 参数 | 必填 | 默认 | choices / 说明 |
|---|---|---|---|
| `--root` | false | `research_runs` | 见 parser 类型及子命令语义 |
| `--case-id` | true | `None` | 见 parser 类型及子命令语义 |
| `--run-id` | false | `None` | Defaults to most recent run |

## `research cancel`

- **Command**：`python -m code_engine.cli.research cancel`（等价 `code-research cancel`）
- **Purpose**：持久记录安全停止请求；不承诺撤销远端 in-flight。
- **Required arguments**：`--case-id`；业务条件必填以运行错误和下表为准。
- **Optional arguments**：`--root`、`--run-id`。
- **Relevant environment variables**：无本命令专属密钥；不会访问真实 .env 内容。
- **Source file**：[src/code_engine/cli/research.py](../src/code_engine/cli/research.py)，执行服务为 [research/runner.py](../src/code_engine/research/runner.py)、storage.py、budget.py、adapters.py；Atlas 为 research_review_service.py / explorer/research_review.py。
- **Verification method**：实际 `cancel --help` exit 0；离线集成/权限/账本测试详见 RESEARCH_CLI_INTEGRATION_REPORT.md；真实付费与研究未执行。
- **Execution side effects**：写 cancel.request.json，不改封存科学文件。
- **Availability status**：**AVAILABLE_AND_VERIFIED**（帮助；业务前提独立）。

| 参数 | 必填 | 默认 | choices / 说明 |
|---|---|---|---|
| `--root` | false | `research_runs` | 见 parser 类型及子命令语义 |
| `--case-id` | true | `None` | 见 parser 类型及子命令语义 |
| `--run-id` | false | `None` | Defaults to most recent run |

## `research report`

- **Command**：`python -m code_engine.cli.research report`（等价 `code-research report`）
- **Purpose**：验证封存 report/state 并查看或以新文件导出报告。
- **Required arguments**：`--case-id`；业务条件必填以运行错误和下表为准。
- **Optional arguments**：`--root`、`--run-id`、`--output`。
- **Relevant environment variables**：无本命令专属密钥；不会访问真实 .env 内容。
- **Source file**：[src/code_engine/cli/research.py](../src/code_engine/cli/research.py)，执行服务为 [research/runner.py](../src/code_engine/research/runner.py)、storage.py、budget.py、adapters.py；Atlas 为 research_review_service.py / explorer/research_review.py。
- **Verification method**：实际 `report --help` exit 0；离线集成/权限/账本测试详见 RESEARCH_CLI_INTEGRATION_REPORT.md；真实付费与研究未执行。
- **Execution side effects**：读取并校验封存结果；--output 新建导出文件，已存在则拒绝。
- **Availability status**：**AVAILABLE_AND_VERIFIED**（帮助；业务前提独立）。

| 参数 | 必填 | 默认 | choices / 说明 |
|---|---|---|---|
| `--root` | false | `research_runs` | 见 parser 类型及子命令语义 |
| `--case-id` | true | `None` | 见 parser 类型及子命令语义 |
| `--run-id` | false | `None` | Defaults to most recent run |
| `--output` | false | `None` | 见 parser 类型及子命令语义 |

## `research review`

- **Command**：`python -m code_engine.cli.research review`（等价 `code-research review`）
- **Purpose**：默认查询实际交付位置；--deliver 导入并分配到标记隔离 Atlas，不 activation。
- **Required arguments**：`--case-id`；业务条件必填以运行错误和下表为准。
- **Optional arguments**：`--root`、`--run-id`、`--deliver`、`--database-url`、`--owner-username`、`--base-url`。
- **Relevant environment variables**：必须显式数据库 URL，不能借 ATLAS_DATABASE_URL 自动选择生产目标。
- **Source file**：[src/code_engine/cli/research.py](../src/code_engine/cli/research.py)，执行服务为 [research/runner.py](../src/code_engine/research/runner.py)、storage.py、budget.py、adapters.py；Atlas 为 research_review_service.py / explorer/research_review.py。
- **Verification method**：实际 `review --help` exit 0；离线集成/权限/账本测试详见 RESEARCH_CLI_INTEGRATION_REPORT.md；真实付费与研究未执行。
- **Execution side effects**：--deliver 可写明确隔离的 ReviewItem/Assignment/Audit 与交付sidecar；无默认生产库。
- **Availability status**：**AVAILABLE_AND_VERIFIED**（帮助；业务前提独立）。

| 参数 | 必填 | 默认 | choices / 说明 |
|---|---|---|---|
| `--root` | false | `research_runs` | 见 parser 类型及子命令语义 |
| `--case-id` | true | `None` | 见 parser 类型及子命令语义 |
| `--run-id` | false | `None` | Defaults to most recent run |
| `--deliver` | false | `False` | Import/assign only into an explicitly marked isolated Atlas DB; no activation |
| `--database-url` | false | `None` | 见 parser 类型及子命令语义 |
| `--owner-username` | false | `None` | 见 parser 类型及子命令语义 |
| `--base-url` | false | `http://127.0.0.1:8765` | 见 parser 类型及子命令语义 |

## `research readiness`

- **Command**：`python -m code_engine.cli.research readiness`（等价 `code-research readiness`）
- **Purpose**：检查本地配置/批准/价格证明、依赖、凭据存在性、frozen plan 和现有 transport runtime；零网络探测。
- **Required arguments**：`--case-id`；业务条件必填以运行错误和下表为准。
- **Optional arguments**：`--root`、`--run-id`。
- **Relevant environment variables**：真实模型路径读取 DEEPSEEK_API_KEY；NCBI 客户端按原配置读取 NCBI_*；模型/定价以显式执行配置为准，不靠密钥存在推断授权。
- **Source file**：[src/code_engine/cli/research.py](../src/code_engine/cli/research.py)，执行服务为 [research/runner.py](../src/code_engine/research/runner.py)、storage.py、budget.py、adapters.py；Atlas 为 research_review_service.py / explorer/research_review.py。
- **Verification method**：实际 `readiness --help` exit 0；离线集成/权限/账本测试详见 RESEARCH_CLI_INTEGRATION_REPORT.md；真实付费与研究未执行。
- **Execution side effects**：读配置/证明与版本，临时目录验证预算结构；不发请求、不读凭据值、不修改正式数据库。
- **Availability status**：**AVAILABLE_AND_VERIFIED**（帮助；业务前提独立）。

| 参数 | 必填 | 默认 | choices / 说明 |
|---|---|---|---|
| `--root` | false | `research_runs` | 见 parser 类型及子命令语义 |
| `--case-id` | true | `None` | 见 parser 类型及子命令语义 |
| `--run-id` | false | `None` | Defaults to most recent run |

## `research init-review`

- **Command**：`python -m code_engine.cli.research init-review`（等价 `code-research init-review`）
- **Purpose**：只在全新 SQLite 路径初始化现有 Atlas schema、Owner、开发 scope marker 和空展示目录。
- **Required arguments**：`--database-path`、`--owner-username`；业务条件必填以运行错误和下表为准。
- **Optional arguments**：`--display-name`、`--password-env`。
- **Relevant environment variables**：--password-env 动态指定变量，否则交互输入；内部显式设置并恢复 ATLAS_DATABASE_URL。
- **Source file**：[src/code_engine/cli/research.py](../src/code_engine/cli/research.py)，执行服务为 [research/runner.py](../src/code_engine/research/runner.py)、storage.py、budget.py、adapters.py；Atlas 为 research_review_service.py / explorer/research_review.py。
- **Verification method**：实际 `init-review --help` exit 0；离线集成/权限/账本测试详见 RESEARCH_CLI_INTEGRATION_REPORT.md；真实付费与研究未执行。
- **Execution side effects**：仅对指定全新 SQLite 做 migration/账号/marker/空展示目录写入；拒绝存在目标，不修改生产schema。
- **Availability status**：**AVAILABLE_AND_VERIFIED**（帮助；业务前提独立）。

| 参数 | 必填 | 默认 | choices / 说明 |
|---|---|---|---|
| `--database-path` | true | `None` | 见 parser 类型及子命令语义 |
| `--owner-username` | true | `None` | 见 parser 类型及子命令语义 |
| `--display-name` | false | `Research Owner` | 见 parser 类型及子命令语义 |
| `--password-env` | false | `None` | 见 parser 类型及子命令语义 |

## `research configure`

- **Command**：`python -m code_engine.cli.research configure`（等价 `code-research configure`）
- **Purpose**：从显式价格证明生成 Case-bound 模型/预算配置；不批准扣费。
- **Required arguments**：`--case-id`、`--output`、`--pricing-proof`、`--model-budget-usd`、`--max-request-usd`、`--max-dispatches`；业务条件必填以运行错误和下表为准。
- **Optional arguments**：`--model`、`--max-input-tokens`、`--max-output-tokens`、`--max-attempts`。
- **Relevant environment variables**：无本命令专属密钥；不会访问真实 .env 内容。
- **Source file**：[src/code_engine/cli/research.py](../src/code_engine/cli/research.py)，执行服务为 [research/runner.py](../src/code_engine/research/runner.py)、storage.py、budget.py、adapters.py；Atlas 为 research_review_service.py / explorer/research_review.py。
- **Verification method**：实际 `configure --help` exit 0；离线集成/权限/账本测试详见 RESEARCH_CLI_INTEGRATION_REPORT.md；真实付费与研究未执行。
- **Execution side effects**：写新 execution config，默认拒绝覆盖；无模型请求/批准。
- **Availability status**：**AVAILABLE_AND_VERIFIED**（帮助；业务前提独立）。

| 参数 | 必填 | 默认 | choices / 说明 |
|---|---|---|---|
| `--case-id` | true | `None` | 见 parser 类型及子命令语义 |
| `--output` | true | `None` | 见 parser 类型及子命令语义 |
| `--pricing-proof` | true | `None` | 见 parser 类型及子命令语义 |
| `--model` | false | `deepseek-flash` | deepseek-flash |
| `--model-budget-usd` | true | `None` | 见 parser 类型及子命令语义 |
| `--max-request-usd` | true | `None` | 见 parser 类型及子命令语义 |
| `--max-dispatches` | true | `None` | 见 parser 类型及子命令语义 |
| `--max-input-tokens` | false | `131072` | 见 parser 类型及子命令语义 |
| `--max-output-tokens` | false | `32768` | 见 parser 类型及子命令语义 |
| `--max-attempts` | false | `1` | 1,2 |

## `research authorize`

- **Command**：`python -m code_engine.cli.research authorize`（等价 `code-research authorize`）
- **Purpose**：单独记录 single_case_research_model_spend 显式批准并绑定配置 hash；不发送请求。
- **Required arguments**：`--execution-config`、`--confirm-model-spend`；业务条件必填以运行错误和下表为准。
- **Optional arguments**：无。
- **Relevant environment variables**：无本命令专属密钥；不会访问真实 .env 内容。
- **Source file**：[src/code_engine/cli/research.py](../src/code_engine/cli/research.py)，执行服务为 [research/runner.py](../src/code_engine/research/runner.py)、storage.py、budget.py、adapters.py；Atlas 为 research_review_service.py / explorer/research_review.py。
- **Verification method**：实际 `authorize --help` exit 0；离线集成/权限/账本测试详见 RESEARCH_CLI_INTEGRATION_REPORT.md；真实付费与研究未执行。
- **Execution side effects**：写独立批准文件和配置中的 authorization hash；既有批准拒绝覆盖；无模型请求。
- **Availability status**：**AVAILABLE_AND_VERIFIED**（帮助；业务前提独立）。

| 参数 | 必填 | 默认 | choices / 说明 |
|---|---|---|---|
| `--execution-config` | true | `None` | 见 parser 类型及子命令语义 |
| `--confirm-model-spend` | true | `False` | 见 parser 类型及子命令语义 |

## 参数与状态的额外约束

- max-downloads 在 1..499，Case 累计去重，不能通过新 run 提高最初 Case 上限；max-deep-papers 与 max-pairs 为独立 per-run 工作容量。
- --offline-recording 仅接收 external transport recording v1；不能注入已完成科学 stage；--no-api/--no-network 可否决执行。
- configure 生成配置后仍 AUTHORIZATION_REQUIRED；只有独立 authorize 操作才记录本 Case 新批准，历史 pilot/FMNT 批准不通用。
- --api --network 是请求许可开关，不代替费用批准；secret 只从本地安全环境读取。
- 正式 eligible L3/L4 通用 dispatch 尚未接通，记录 BLOCKED；没有虚构成功命令。
- 既有 run_case_to_atlas 的 handoff/sync 有 activation 副作用，新 Research 开发交付不会调用它。
- stage COMPLETED 表示对应模块执行了，不代表科学资格被批准；报告/评判始终无正式科学权威。
- report/export 拒绝覆盖目标；resume 新建版本；UNKNOWN 需保留阻断，未提供对账解除命令。

---

# 原始 CLI 审计快照（集成前验证结果，仅供追溯）

# C.O.D.E. 真实命令索引

审计日期：2026-11-15；HEAD `7be69e6b0cc7292af37a6290dcc9863e4038bb9d` + 当时工作区。

## 1. 验证范围及状态定义

本轮使用 `/home/vincent/miniconda3/envs/code_env/bin/python -B`（3.11.15），cwd 为项目根，`PYTHONPATH=src`、`PYTHONDONTWRITEBYTECODE=1`。只执行帮助/安装元数据/本地文件检查，没有科研运行、网络、API、DB 操作或业务测试。默认 shell 的 python 不可用，因此例子中的 python 要先激活该环境；这些结果不是 `/usr/bin/python3` 的验证。初始 exec sandbox 因 bwrap 缺失未启动，改用可用执行接口读取/执行本地帮助。

包内 CLI 共 **68** 个，**53** 个 `--help` exit 0，**15** 个导入失败。53 个中 visualize 只打印 NOT_IMPLEMENTED 提示，不算实际功能。额外 9 个包模块帮助 exit 0；5 个 tools 中 2 个帮助成功、3 个失败。失败最先报 SQLAlchemy/Alembic 缺失，未安装依赖。源码及测试静态阅读不算业务执行验证。

| Availability status | 含义 |
|---|---|
| AVAILABLE_AND_VERIFIED | 帮助入口成功且实现不是占位；只证明参数解析可进入 |
| AVAILABLE_NOT_EXECUTED | 源码有可识别命令入口，本轮未运行该入口；不保证依赖/输入完备 |
| INTERNAL_API_ONLY | 函数/类/辅助模块，未暴露可用用户命令 |
| PARTIAL | 导入失败、历史固定案例入口、条件/接线限制，不能作为当前可用产品命令 |
| NOT_IMPLEMENTED | 没有发现相应命令或明确占位 |

以下每条 Verification method 区分 help 与静态检查。参数注册片段直接从 AST 提取，不按函数名猜命令；required/optional 是 parser 层声明，不含所有业务前提。位置参数、互斥组、子命令和条件必填必须结合源文件及 help；用户命令只取带 `__main__` 的入口。参数名动态由循环生成时保留源码表达式，不能复制表达式当值。

环境变量列是入口及其相关阶段的配置清单，**不表示每条命令会读取所有变量，也不表示设置即可授权**；直接读取另行注明。父模块传递的默认值、动态 `--password-env` 及 dotenv 加载需看参数/调用链。普通文件输出命令要求有效输入和可写 output；回放要求兼容的旧 run；发布需通过科学门控；数据库命令需依赖、真实目标与迁移；服务需端口可用。

## 2. 安装入口、服务、Shell、MCP、队列总览

| Command / capability | Purpose / arguments / environment | Source file | Verification method | Execution side effects | Availability status |
|---|---|---|---|---|---|
| console_scripts / project.scripts | 无；安装的本项目 entry_points=[] | pyproject.toml；installed metadata | importlib.metadata 本轮读取 | 只读元数据 | NOT_IMPLEMENTED |
| python -m code_engine | 无 __main__.py | src/code_engine/ | 文件枚举 | 未执行 | NOT_IMPLEMENTED |
| MCP tools/server | 未发现 FastMCP/@mcp/mcp.server 注册或启动入口 | src/、scripts/、tools/ 静态扫描 | 不调用外部 MCP | 无 | NOT_IMPLEMENTED |
| FastAPI / Uvicorn Research Run API | 未发现真实研究提交/队列 API | 同上 | 静态扫描；Atlas 为 Flask | 无 | NOT_IMPLEMENTED |
| research status/cancel/retry | 没有统一队列用户命令；run/resume 和编排状态文件另列 | workflow/、orchestration/ | 静态检查 | 无 | NOT_IMPLEMENTED |
| Shell/PowerShell | 唯一发现 .sh 为 run_11_fulltext_v5.sh；未发现 .ps1 | scripts/ | 文件枚举 | 见附录专项 | PARTIAL |

## 3. 包内 CLI 全量索引

### `atlas_db_backup`

- **Command**：`python -m code_engine.cli.atlas_db_backup`
- **Purpose**：备份 Atlas SQLite 并生成校验信息。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`parser.add_argument("--database-url", default=None)`；`parser.add_argument("--output-dir", default="data/backups")`；`parser.add_argument("--actor-user-id")`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/atlas_db_backup.py](../src/code_engine/cli/atlas_db_backup.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.atlas_db_backup --help`，exit 1；业务未执行。
- **Execution side effects**：先向源 DB 写 backup_created 审计记录，再读取并在线备份，写 hash manifest；不是只读动作或整套科学文件备份。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/atlas_db_backup.py", line 11, in <module>
    from code_engine.system_b.persistence.database import create_atlas_engine, database_url, session_factory, session_scope, sqlite_path_from_url
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/persistence/database.py", line 10, in <module>
    from sqlalchemy import create_engine, event, text
ModuleNotFoundError: No module named 'sqlalchemy'
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/atlas_db_backup.py:17
parser.add_argument("--database-url", default=None)
# src/code_engine/cli/atlas_db_backup.py:18
parser.add_argument("--output-dir", default="data/backups")
# src/code_engine/cli/atlas_db_backup.py:19
parser.add_argument("--actor-user-id")
```

### `atlas_db_check`

- **Command**：`python -m code_engine.cli.atlas_db_check`
- **Purpose**：检查 SQLite 完整性、外键与 schema。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`parser.add_argument("--database-url", default=None)`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/atlas_db_check.py](../src/code_engine/cli/atlas_db_check.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.atlas_db_check --help`，exit 1；业务未执行。
- **Execution side effects**：检查目标 DB，但 engine 会创建父目录/chmod、设置 journal_mode=WAL；不是严格 read-only 连接，错误路径可能创建空 DB；本轮仅 help。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/atlas_db_check.py", line 7, in <module>
    from code_engine.system_b.persistence.database import create_atlas_engine, database_url, sqlite_health
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/persistence/database.py", line 10, in <module>
    from sqlalchemy import create_engine, event, text
ModuleNotFoundError: No module named 'sqlalchemy'
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/atlas_db_check.py:12
parser.add_argument("--database-url", default=None)
```

### `atlas_db_import_legacy`

- **Command**：`python -m code_engine.cli.atlas_db_import_legacy`
- **Purpose**：将旧 JSON 用户/评审资料导入 SQLite。
- **Required arguments**：`parser.add_argument("--review-root", required=True)`
- **Optional arguments**：`parser.add_argument("--database-url", default=None)`；`parser.add_argument("--users-file")`；`parser.add_argument("--namespace", default="test", choices=("pilot", "production", "calibration", "test"))`；`parser.add_argument("--dry-run", action="store_true")`；`parser.add_argument("--no-backup", action="store_true")`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/atlas_db_import_legacy.py](../src/code_engine/cli/atlas_db_import_legacy.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.atlas_db_import_legacy --help`，exit 1；业务未执行。
- **Execution side effects**：业务执行可能写/迁移/修复/替换 DB；apply、confirm 等具体开关见参数和源码，不是纯查询。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/atlas_db_import_legacy.py", line 8, in <module>
    from sqlalchemy import select
ModuleNotFoundError: No module named 'sqlalchemy'
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/atlas_db_import_legacy.py:105
parser.add_argument("--database-url", default=None)
# src/code_engine/cli/atlas_db_import_legacy.py:106
parser.add_argument("--users-file")
# src/code_engine/cli/atlas_db_import_legacy.py:107
parser.add_argument("--review-root", required=True)
# src/code_engine/cli/atlas_db_import_legacy.py:108
parser.add_argument("--namespace", default="test", choices=("pilot", "production", "calibration", "test"))
# src/code_engine/cli/atlas_db_import_legacy.py:109
parser.add_argument("--dry-run", action="store_true")
# src/code_engine/cli/atlas_db_import_legacy.py:110
parser.add_argument("--no-backup", action="store_true")
```

### `atlas_db_init`

- **Command**：`python -m code_engine.cli.atlas_db_init`
- **Purpose**：初始化 Atlas 数据库并迁移。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`parser.add_argument("--database-url", default=None)`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/atlas_db_init.py](../src/code_engine/cli/atlas_db_init.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.atlas_db_init --help`，exit 1；业务未执行。
- **Execution side effects**：业务执行可能写/迁移/修复/替换 DB；apply、confirm 等具体开关见参数和源码，不是纯查询。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/atlas_db_init.py", line 7, in <module>
    from alembic import command
ImportError: cannot import name 'command' from 'alembic' (unknown location)
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/atlas_db_init.py:21
parser.add_argument("--database-url", default=None)
```

### `atlas_db_migrate`

- **Command**：`python -m code_engine.cli.atlas_db_migrate`
- **Purpose**：迁移 Atlas 数据库至指定 revision。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`parser.add_argument("--database-url", default=None)`；`parser.add_argument("--revision", default="head")`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/atlas_db_migrate.py](../src/code_engine/cli/atlas_db_migrate.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.atlas_db_migrate --help`，exit 1；业务未执行。
- **Execution side effects**：业务执行可能写/迁移/修复/替换 DB；apply、confirm 等具体开关见参数和源码，不是纯查询。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/atlas_db_migrate.py", line 7, in <module>
    from alembic import command
ImportError: cannot import name 'command' from 'alembic' (unknown location)
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/atlas_db_migrate.py:15
parser.add_argument("--database-url", default=None)
# src/code_engine/cli/atlas_db_migrate.py:16
parser.add_argument("--revision", default="head")
```

### `atlas_db_repair_orphans`

- **Command**：`python -m code_engine.cli.atlas_db_repair_orphans`
- **Purpose**：审计或修复孤立记录。
- **Required arguments**：`parser.add_argument("--repair-plan", type=Path, required=True)`
- **Optional arguments**：`parser.add_argument("--database-url", default=None)`；`parser.add_argument("--expected-database-sha256")`；`parser.add_argument("--apply", action="store_true")`；`parser.add_argument("--dry-run", action="store_true")`；`parser.add_argument("--json", action="store_true")`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/atlas_db_repair_orphans.py](../src/code_engine/cli/atlas_db_repair_orphans.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.atlas_db_repair_orphans --help`，exit 1；业务未执行。
- **Execution side effects**：业务执行可能写/迁移/修复/替换 DB；apply、confirm 等具体开关见参数和源码，不是纯查询。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/atlas_db_repair_orphans.py", line 10, in <module>
    from sqlalchemy import create_engine, text
ModuleNotFoundError: No module named 'sqlalchemy'
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/atlas_db_repair_orphans.py:251
parser.add_argument("--database-url", default=None)
# src/code_engine/cli/atlas_db_repair_orphans.py:252
parser.add_argument("--repair-plan", type=Path, required=True)
# src/code_engine/cli/atlas_db_repair_orphans.py:253
parser.add_argument("--expected-database-sha256")
# src/code_engine/cli/atlas_db_repair_orphans.py:254
parser.add_argument("--apply", action="store_true")
# src/code_engine/cli/atlas_db_repair_orphans.py:255
parser.add_argument("--dry-run", action="store_true")
# src/code_engine/cli/atlas_db_repair_orphans.py:256
parser.add_argument("--json", action="store_true")
```

### `atlas_db_restore`

- **Command**：`python -m code_engine.cli.atlas_db_restore`
- **Purpose**：从备份恢复数据库。
- **Required arguments**：`parser.add_argument("--backup-file", required=True)`
- **Optional arguments**：`parser.add_argument("--database-url", default=None)`；`parser.add_argument("--confirm-restore", action="store_true")`；`parser.add_argument("--actor-user-id")`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/atlas_db_restore.py](../src/code_engine/cli/atlas_db_restore.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.atlas_db_restore --help`，exit 1；业务未执行。
- **Execution side effects**：业务执行可能写/迁移/修复/替换 DB；apply、confirm 等具体开关见参数和源码，不是纯查询。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/atlas_db_restore.py", line 8, in <module>
    from code_engine.cli.atlas_db_backup import main as backup_main
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/atlas_db_backup.py", line 11, in <module>
    from code_engine.system_b.persistence.database import create_atlas_engine, database_url, session_factory, session_scope, sqlite_path_from_url
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/persistence/database.py", line 10, in <module>
    from sqlalchemy import create_engine, event, text
ModuleNotFoundError: No module named 'sqlalchemy'
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/atlas_db_restore.py:15
parser.add_argument("--database-url", default=None)
# src/code_engine/cli/atlas_db_restore.py:16
parser.add_argument("--backup-file", required=True)
# src/code_engine/cli/atlas_db_restore.py:17
parser.add_argument("--confirm-restore", action="store_true")
# src/code_engine/cli/atlas_db_restore.py:18
parser.add_argument("--actor-user-id")
```

### `atlas_publish_handoff`

- **Command**：`python -m code_engine.cli.atlas_publish_handoff`
- **Purpose**：从已有 run 发布或预览 handoff。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`p.add_argument("--source-inventory",type=Path)`；`p.add_argument("--batch-id")`；`p.add_argument("--runs-root",type=Path,default=Path("runs"))`；`p.add_argument("--snapshot-root",type=Path)`；`p.add_argument("--backfill",action="store_true")`；`p.add_argument("--offline",action="store_true")`；`p.add_argument("--dry-run",action="store_true")`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/atlas_publish_handoff.py](../src/code_engine/cli/atlas_publish_handoff.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.atlas_publish_handoff --help`，exit 1；业务未执行。
- **Execution side effects**：发布 handoff/ATLAS_READY 和 snapshot；dry-run 预览；不等于 Owner 已有 assignment。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/atlas_publish_handoff.py", line 6, in <module>
    from code_engine.integration.atlas_handoff import HANDOFF_SCHEMA_VERSION, HandoffError, build_handoff_manifest, publish_atlas_handoff
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/__init__.py", line 4, in <module>
    from .atlas_publish import publish_completed_scientific_run
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/atlas_publish.py", line 20, in <module>
    from code_engine.system_b.system_a_sync import sync_system_a
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/system_a_sync.py", line 13, in <module>
    from sqlalchemy import select
ModuleNotFoundError: No module named 'sqlalchemy'
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/atlas_publish_handoff.py:37
p.add_argument("--source-inventory",type=Path)
# src/code_engine/cli/atlas_publish_handoff.py:37
p.add_argument("--batch-id")
# src/code_engine/cli/atlas_publish_handoff.py:37
p.add_argument("--runs-root",type=Path,default=Path("runs"))
# src/code_engine/cli/atlas_publish_handoff.py:37
p.add_argument("--snapshot-root",type=Path)
# src/code_engine/cli/atlas_publish_handoff.py:37
p.add_argument("--backfill",action="store_true")
# src/code_engine/cli/atlas_publish_handoff.py:37
p.add_argument("--offline",action="store_true")
# src/code_engine/cli/atlas_publish_handoff.py:37
p.add_argument("--dry-run",action="store_true")
```

### `atlas_user_admin`

- **Command**：`python -m code_engine.cli.atlas_user_admin`
- **Purpose**：账号与 legacy 邀请管理；create-owner 使用 DB。
- **Required arguments**：`q.add_argument("--users-file",required=True)`；`q.add_argument("--username",required=True)`；`q.add_argument("--display-name",required=True)`；`q.add_argument("--users-file",required=True)`；`q.add_argument("--users-file",required=True)`；`q.add_argument("--username",required=True)`；`q.add_argument("--users-file",required=True)`；`q.add_argument("--label",required=True)`；`q.add_argument("--expires-in-days",type=int,required=True)`；`q.add_argument("--users-file",required=True)`；`q.add_argument("--users-file",required=True)`；`q.add_argument("--label",required=True)`；`q.add_argument("--username",required=True)`；`q.add_argument("--display-name",required=True)`
- **Optional arguments**：`q.add_argument("--password-env")`；`q.add_argument("--role",choices=("admin","developer","reviewer","adjudicator","researcher","pharma"),default="reviewer")`；`q.add_argument("--role",choices=("admin","developer","reviewer","adjudicator","researcher","pharma"),default="reviewer")`；`q.add_argument("--max-uses",type=int,default=1)`；`q.add_argument("--created-by",default="admin")`；`q.add_argument("--database-url",default=None)`；`q.add_argument("--password-env")`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/atlas_user_admin.py](../src/code_engine/cli/atlas_user_admin.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.atlas_user_admin --help`，exit 1；业务未执行。
- **Execution side effects**：create-owner 写 DB；其他创建/重置/禁用写 users-file；list 子命令只读 legacy 文件。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/atlas_user_admin.py", line 7, in <module>
    from code_engine.system_b.persistence.database import create_atlas_engine,database_url,session_factory,session_scope
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/persistence/database.py", line 10, in <module>
    from sqlalchemy import create_engine, event, text
ModuleNotFoundError: No module named 'sqlalchemy'
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/atlas_user_admin.py:22
sub.add_parser(name)
# src/code_engine/cli/atlas_user_admin.py:22
q.add_argument("--users-file",required=True)
# src/code_engine/cli/atlas_user_admin.py:22
q.add_argument("--username",required=True)
# src/code_engine/cli/atlas_user_admin.py:22
q.add_argument("--password-env")
# src/code_engine/cli/atlas_user_admin.py:23
q.add_argument("--display-name",required=True)
# src/code_engine/cli/atlas_user_admin.py:23
q.add_argument("--role",choices=("admin","developer","reviewer","adjudicator","researcher","pharma"),default="reviewer")
# src/code_engine/cli/atlas_user_admin.py:24
sub.add_parser("list-users")
# src/code_engine/cli/atlas_user_admin.py:24
q.add_argument("--users-file",required=True)
# src/code_engine/cli/atlas_user_admin.py:25
sub.add_parser("disable-user")
# src/code_engine/cli/atlas_user_admin.py:25
q.add_argument("--users-file",required=True)
# src/code_engine/cli/atlas_user_admin.py:25
q.add_argument("--username",required=True)
# src/code_engine/cli/atlas_user_admin.py:26
sub.add_parser("create-invite")
# src/code_engine/cli/atlas_user_admin.py:26
q.add_argument("--users-file",required=True)
# src/code_engine/cli/atlas_user_admin.py:26
q.add_argument("--label",required=True)
# src/code_engine/cli/atlas_user_admin.py:26
q.add_argument("--role",choices=("admin","developer","reviewer","adjudicator","researcher","pharma"),default="reviewer")
# src/code_engine/cli/atlas_user_admin.py:26
q.add_argument("--max-uses",type=int,default=1)
# src/code_engine/cli/atlas_user_admin.py:26
q.add_argument("--expires-in-days",type=int,required=True)
# src/code_engine/cli/atlas_user_admin.py:26
q.add_argument("--created-by",default="admin")
# src/code_engine/cli/atlas_user_admin.py:27
sub.add_parser("list-invites")
# src/code_engine/cli/atlas_user_admin.py:27
q.add_argument("--users-file",required=True)
# src/code_engine/cli/atlas_user_admin.py:28
sub.add_parser("disable-invite")
# src/code_engine/cli/atlas_user_admin.py:28
q.add_argument("--users-file",required=True)
# src/code_engine/cli/atlas_user_admin.py:28
q.add_argument("--label",required=True)
# src/code_engine/cli/atlas_user_admin.py:29
sub.add_parser("create-owner")
# src/code_engine/cli/atlas_user_admin.py:29
q.add_argument("--database-url",default=None)
# src/code_engine/cli/atlas_user_admin.py:29
q.add_argument("--username",required=True)
# src/code_engine/cli/atlas_user_admin.py:29
q.add_argument("--display-name",required=True)
# src/code_engine/cli/atlas_user_admin.py:29
q.add_argument("--password-env")
```

### `audit_system_a_v2`

- **Command**：`python -m code_engine.cli.audit_system_a_v2`
- **Purpose**：审计 System A 运行产物。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`parser.add_argument("--runs-root", type=Path, default=Path("runs"))`；`parser.add_argument("--projection-root", type=Path, default=Path("system_b_outputs/system_a_sync"))`；`parser.add_argument("--output", type=Path)`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/audit_system_a_v2.py](../src/code_engine/cli/audit_system_a_v2.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.audit_system_a_v2 --help`，exit 1；业务未执行。
- **Execution side effects**：读取输入，生成检查/审计/汇总报告；不等于正式科学执行。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/audit_system_a_v2.py", line 8, in <module>
    from code_engine.integration.atlas_handoff import build_handoff_manifest, sha256_file
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/__init__.py", line 4, in <module>
    from .atlas_publish import publish_completed_scientific_run
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/atlas_publish.py", line 20, in <module>
    from code_engine.system_b.system_a_sync import sync_system_a
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/system_a_sync.py", line 13, in <module>
    from sqlalchemy import select
ModuleNotFoundError: No module named 'sqlalchemy'
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/audit_system_a_v2.py:66
parser.add_argument("--runs-root", type=Path, default=Path("runs"))
# src/code_engine/cli/audit_system_a_v2.py:67
parser.add_argument("--projection-root", type=Path, default=Path("system_b_outputs/system_a_sync"))
# src/code_engine/cli/audit_system_a_v2.py:68
parser.add_argument("--output", type=Path)
```

### `backfill_formal_graph`

- **Command**：`python -m code_engine.cli.backfill_formal_graph`
- **Purpose**：回填已有运行的 formal graph，按选项发布或同步。
- **Required arguments**：`parser.add_argument("runs", nargs="+", type=Path)`
- **Optional arguments**：`parser.add_argument("--report-json", type=Path)`；`parser.add_argument("--publish-handoff", action="store_true")`；`parser.add_argument("--sync", action="store_true")`；`parser.add_argument("--dry-run", action="store_true")`；`parser.add_argument("--runs-root", type=Path, default=Path("runs"))`；`parser.add_argument("--output-root", type=Path, default=Path("system_b_outputs/system_a_sync"))`；`parser.add_argument("--database-write", action="store_true")`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/backfill_formal_graph.py](../src/code_engine/cli/backfill_formal_graph.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.backfill_formal_graph --help`，exit 0；业务未执行。
- **Execution side effects**：回填科学产物；publish-handoff/sync 选项可能发布、写 DB 或激活。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: backfill_formal_graph.py [-h] [--report-json REPORT_JSON]
                                [--publish-handoff] [--sync] [--dry-run]
                                [--runs-root RUNS_ROOT]
                                [--output-root OUTPUT_ROOT] [--database-write]
                                runs [runs ...]

positional arguments:
  runs

options:
  -h, --help            show this help message and exit
  --report-json REPORT_JSON
  --publish-handoff
  --sync
  --dry-run
  --runs-root RUNS_ROOT
  --output-root OUTPUT_ROOT
  --database-write
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/backfill_formal_graph.py:155
parser.add_argument("runs", nargs="+", type=Path)
# src/code_engine/cli/backfill_formal_graph.py:156
parser.add_argument("--report-json", type=Path)
# src/code_engine/cli/backfill_formal_graph.py:157
parser.add_argument("--publish-handoff", action="store_true")
# src/code_engine/cli/backfill_formal_graph.py:158
parser.add_argument("--sync", action="store_true")
# src/code_engine/cli/backfill_formal_graph.py:159
parser.add_argument("--dry-run", action="store_true")
# src/code_engine/cli/backfill_formal_graph.py:160
parser.add_argument("--runs-root", type=Path, default=Path("runs"))
# src/code_engine/cli/backfill_formal_graph.py:161
parser.add_argument("--output-root", type=Path, default=Path("system_b_outputs/system_a_sync"))
# src/code_engine/cli/backfill_formal_graph.py:162
parser.add_argument("--database-write", action="store_true")
```

### `batch_discovery`

- **Command**：`python -m code_engine.cli.batch_discovery`
- **Purpose**：按 prompt bank 批量运行 discovery。
- **Required arguments**：`parser.add_argument("--prompt-bank", required=True)`
- **Optional arguments**：`parser.add_argument("--run-dir")`；`parser.add_argument("--max-prompts", type=int)`；`parser.add_argument("--l1-mode", choices=("abstract_screening", "progressive_fulltext", "fulltext_oracle", "legacy"), default="abstract_screening")`；`parser.add_argument("--sample-conflicts", type=int, default=300)`；`parser.add_argument("--min-abstract-conflict-entropy", type=float, default=0.65)`；`parser.add_argument("--min-abstract-evidence-count", type=int, default=3)`；`parser.add_argument("--dry-run", action="store_true", default=True)`；`parser.add_argument("--no-api", action="store_true")`；`parser.add_argument("--no-network", action="store_true")`；`parser.add_argument("--resume", action="store_true")`；`parser.add_argument("--annotations")`；`parser.add_argument("--external-validation", action="store_true")`；`parser.add_argument("--no-external-validation", action="store_true")`；`parser.add_argument("--validation-query-mode", choices=("auto", "local_index", "remote_api", "cache_only", "disabled"), default="auto")`；`parser.add_argument("--validation-index-dir")`；`parser.add_argument("--validation-cache-dir")`；`parser.add_argument("--batch-external-validation", action="store_true")`；`parser.add_argument("--no-batch-external-validation", action="store_true")`；`parser.add_argument("--batch-validation-query-mode", choices=("auto", "local_index", "remote_api", "cache_only", "disabled"), default="disabled")`；`parser.add_argument("--batch-validation-index-dir")`；`parser.add_argument("--batch-validation-cache-dir")`；`parser.add_argument("--batch-validation-max-anchors", type=int, default=100)`；`parser.add_argument("--batch-validation-max-query-plans", type=int, default=400)`；`parser.add_argument("--batch-validation-max-records-per-validator", type=int, default=100)`；`parser.add_argument("--batch-validation-max-signals-per-run", type=int, default=500)`；`parser.add_argument("--global-corpus-dir", type=Path)`；`registry.add_argument("--enable-paper-registry", action="store_true", default=True)`；`registry.add_argument("--no-paper-registry", action="store_true")`；`cache.add_argument("--enable-l1-task-cache", action="store_true", default=True)`；`cache.add_argument("--no-l1-task-cache", action="store_true")`；`parser.add_argument("--allow-compatible-l1-task-reuse", action="store_true")`；`parser.add_argument("--update-global-corpus", action="store_true")`；`merge.add_argument("--merge-knowledge-store", action="store_true", default=True)`；`merge.add_argument("--no-merge-knowledge-store", action="store_true")`；`parser.add_argument("--update-global-knowledge-store", action="store_true")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/batch_discovery.py](../src/code_engine/cli/batch_discovery.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.batch_discovery --help`，exit 0；业务未执行。
- **Execution side effects**：写 run/state/artifacts/reports/cache/bundle；execute/api/network 可检索、下载及付费；部分路径可触发发布，不能将 dry-run 当无文件写入。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: batch_discovery.py [-h] --prompt-bank PROMPT_BANK [--run-dir RUN_DIR]
                          [--max-prompts MAX_PROMPTS]
                          [--l1-mode {abstract_screening,progressive_fulltext,fulltext_oracle,legacy}]
                          [--sample-conflicts SAMPLE_CONFLICTS]
                          [--min-abstract-conflict-entropy MIN_ABSTRACT_CONFLICT_ENTROPY]
                          [--min-abstract-evidence-count MIN_ABSTRACT_EVIDENCE_COUNT]
                          [--dry-run] [--no-api] [--no-network] [--resume]
                          [--annotations ANNOTATIONS] [--external-validation]
                          [--no-external-validation]
                          [--validation-query-mode {auto,local_index,remote_api,cache_only,disabled}]
                          [--validation-index-dir VALIDATION_INDEX_DIR]
                          [--validation-cache-dir VALIDATION_CACHE_DIR]
                          [--batch-external-validation]
                          [--no-batch-external-validation]
                          [--batch-validation-query-mode {auto,local_index,remote_api,cache_only,disabled}]
                          [--batch-validation-index-dir BATCH_VALIDATION_INDEX_DIR]
                          [--batch-validation-cache-dir BATCH_VALIDATION_CACHE_DIR]
                          [--batch-validation-max-anchors BATCH_VALIDATION_MAX_ANCHORS]
                          [--batch-validation-max-query-plans BATCH_VALIDATION_MAX_QUERY_PLANS]
                          [--batch-validation-max-records-per-validator BATCH_VALIDATION_MAX_RECORDS_PER_VALIDATOR]
                          [--batch-validation-max-signals-per-run BATCH_VALIDATION_MAX_SIGNALS_PER_RUN]
                          [--global-corpus-dir GLOBAL_CORPUS_DIR]
                          [--enable-paper-registry | --no-paper-registry]
                          [--enable-l1-task-cache | --no-l1-task-cache]
                          [--allow-compatible-l1-task-reuse]
                          [--update-global-corpus]
                          [--merge-knowledge-store | --no-merge-knowledge-store]
                          [--update-global-knowledge-store]

Run batch abstract conflict discovery evaluation

options:
  -h, --help            show this help message and exit
  --prompt-bank PROMPT_BANK
  --run-dir RUN_DIR
  --max-prompts MAX_PROMPTS
  --l1-mode {abstract_screening,progressive_fulltext,fulltext_oracle,legacy}
  --sample-conflicts SAMPLE_CONFLICTS
  --min-abstract-conflict-entropy MIN_ABSTRACT_CONFLICT_ENTROPY
  --min-abstract-evidence-count MIN_ABSTRACT_EVIDENCE_COUNT
  --dry-run
  --no-api
  --no-network
  --resume
  --annotations ANNOTATIONS
  --external-validation
  --no-external-validation
  --validation-query-mode {auto,local_index,remote_api,cache_only,disabled}
  --validation-index-dir VALIDATION_INDEX_DIR
  --validation-cache-dir VALIDATION_CACHE_DIR
  --batch-external-validation
  --no-batch-external-validation
  --batch-validation-query-mode {auto,local_index,remote_api,cache_only,disabled}
  --batch-validation-index-dir BATCH_VALIDATION_INDEX_DIR
  --batch-validation-cache-dir BATCH_VALIDATION_CACHE_DIR
  --batch-validation-max-anchors BATCH_VALIDATION_MAX_ANCHORS
  --batch-validation-max-query-plans BATCH_VALIDATION_MAX_QUERY_PLANS
  --batch-validation-max-records-per-validator BATCH_VALIDATION_MAX_RECORDS_PER_VALIDATOR
  --batch-validation-max-signals-per-run BATCH_VALIDATION_MAX_SIGNALS_PER_RUN
  --global-corpus-dir GLOBAL_CORPUS_DIR
  --enable-paper-registry
  --no-paper-registry
  --enable-l1-task-cache
  --no-l1-task-cache
  --allow-compatible-l1-task-reuse
  --update-global-corpus
  --merge-knowledge-store
  --no-merge-knowledge-store
  --update-global-knowledge-store
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/batch_discovery.py:14
parser.add_argument("--prompt-bank", required=True)
# src/code_engine/cli/batch_discovery.py:15
parser.add_argument("--run-dir")
# src/code_engine/cli/batch_discovery.py:16
parser.add_argument("--max-prompts", type=int)
# src/code_engine/cli/batch_discovery.py:17
parser.add_argument("--l1-mode", choices=("abstract_screening", "progressive_fulltext", "fulltext_oracle", "legacy"), default="abstract_screening")
# src/code_engine/cli/batch_discovery.py:18
parser.add_argument("--sample-conflicts", type=int, default=300)
# src/code_engine/cli/batch_discovery.py:19
parser.add_argument("--min-abstract-conflict-entropy", type=float, default=0.65)
# src/code_engine/cli/batch_discovery.py:20
parser.add_argument("--min-abstract-evidence-count", type=int, default=3)
# src/code_engine/cli/batch_discovery.py:21
parser.add_argument("--dry-run", action="store_true", default=True)
# src/code_engine/cli/batch_discovery.py:22
parser.add_argument("--no-api", action="store_true")
# src/code_engine/cli/batch_discovery.py:23
parser.add_argument("--no-network", action="store_true")
# src/code_engine/cli/batch_discovery.py:24
parser.add_argument("--resume", action="store_true")
# src/code_engine/cli/batch_discovery.py:25
parser.add_argument("--annotations")
# src/code_engine/cli/batch_discovery.py:26
parser.add_argument("--external-validation", action="store_true")
# src/code_engine/cli/batch_discovery.py:27
parser.add_argument("--no-external-validation", action="store_true")
# src/code_engine/cli/batch_discovery.py:28
parser.add_argument("--validation-query-mode", choices=("auto", "local_index", "remote_api", "cache_only", "disabled"), default="auto")
# src/code_engine/cli/batch_discovery.py:29
parser.add_argument("--validation-index-dir")
# src/code_engine/cli/batch_discovery.py:30
parser.add_argument("--validation-cache-dir")
# src/code_engine/cli/batch_discovery.py:31
parser.add_argument("--batch-external-validation", action="store_true")
# src/code_engine/cli/batch_discovery.py:32
parser.add_argument("--no-batch-external-validation", action="store_true")
# src/code_engine/cli/batch_discovery.py:33
parser.add_argument("--batch-validation-query-mode", choices=("auto", "local_index", "remote_api", "cache_only", "disabled"), default="disabled")
# src/code_engine/cli/batch_discovery.py:34
parser.add_argument("--batch-validation-index-dir")
# src/code_engine/cli/batch_discovery.py:35
parser.add_argument("--batch-validation-cache-dir")
# src/code_engine/cli/batch_discovery.py:36
parser.add_argument("--batch-validation-max-anchors", type=int, default=100)
# src/code_engine/cli/batch_discovery.py:37
parser.add_argument("--batch-validation-max-query-plans", type=int, default=400)
# src/code_engine/cli/batch_discovery.py:38
parser.add_argument("--batch-validation-max-records-per-validator", type=int, default=100)
# src/code_engine/cli/batch_discovery.py:39
parser.add_argument("--batch-validation-max-signals-per-run", type=int, default=500)
# src/code_engine/cli/batch_discovery.py:40
parser.add_argument("--global-corpus-dir", type=Path)
# src/code_engine/cli/batch_discovery.py:42
registry.add_argument("--enable-paper-registry", action="store_true", default=True)
# src/code_engine/cli/batch_discovery.py:43
registry.add_argument("--no-paper-registry", action="store_true")
# src/code_engine/cli/batch_discovery.py:45
cache.add_argument("--enable-l1-task-cache", action="store_true", default=True)
# src/code_engine/cli/batch_discovery.py:46
cache.add_argument("--no-l1-task-cache", action="store_true")
# src/code_engine/cli/batch_discovery.py:47
parser.add_argument("--allow-compatible-l1-task-reuse", action="store_true")
# src/code_engine/cli/batch_discovery.py:48
parser.add_argument("--update-global-corpus", action="store_true")
# src/code_engine/cli/batch_discovery.py:50
merge.add_argument("--merge-knowledge-store", action="store_true", default=True)
# src/code_engine/cli/batch_discovery.py:51
merge.add_argument("--no-merge-knowledge-store", action="store_true")
# src/code_engine/cli/batch_discovery.py:52
parser.add_argument("--update-global-knowledge-store", action="store_true")
```

### `benchmark_validation_aggregator`

- **Command**：`python -m code_engine.cli.benchmark_validation_aggregator`
- **Purpose**：汇总验证 benchmark。
- **Required arguments**：`parser.add_argument("--cases", required=True)`；`parser.add_argument("--output", required=True)`
- **Optional arguments**：无独立可确认选项或由委托入口处理。
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/benchmark_validation_aggregator.py](../src/code_engine/cli/benchmark_validation_aggregator.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.benchmark_validation_aggregator --help`，exit 0；业务未执行。
- **Execution side effects**：读取输入，生成检查/审计/汇总报告；不等于正式科学执行。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: benchmark_validation_aggregator.py [-h] --cases CASES --output OUTPUT

Benchmark conservative validation aggregation rules

options:
  -h, --help       show this help message and exit
  --cases CASES
  --output OUTPUT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/benchmark_validation_aggregator.py:11
parser.add_argument("--cases", required=True)
# src/code_engine/cli/benchmark_validation_aggregator.py:12
parser.add_argument("--output", required=True)
```

### `build_validation_index`

- **Command**：`python -m code_engine.cli.build_validation_index`
- **Purpose**：构建外部验证本地索引。
- **Required arguments**：`parser.add_argument("--validator", choices=sorted(BUILDERS), required=True)`；`parser.add_argument("--source", required=True)`；`parser.add_argument("--output-dir", required=True)`
- **Optional arguments**：`parser.add_argument("--source-database-version")`；`parser.add_argument("--max-records", type=int)`；`parser.add_argument("--dry-run", action="store_true")`；`parser.add_argument("--allow-large-source", action="store_true")`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/build_validation_index.py](../src/code_engine/cli/build_validation_index.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.build_validation_index --help`，exit 0；业务未执行。
- **Execution side effects**：读取指定外部数据，写本地验证索引。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: build_validation_index.py [-h] --validator
                                 {chembl,clinical_trials,curated_omics,depmap,lincs,opentargets,reactome}
                                 --source SOURCE --output-dir OUTPUT_DIR
                                 [--source-database-version SOURCE_DATABASE_VERSION]
                                 [--max-records MAX_RECORDS] [--dry-run]
                                 [--allow-large-source]

Build a local validation index from a bounded source fixture

options:
  -h, --help            show this help message and exit
  --validator {chembl,clinical_trials,curated_omics,depmap,lincs,opentargets,reactome}
  --source SOURCE
  --output-dir OUTPUT_DIR
  --source-database-version SOURCE_DATABASE_VERSION
  --max-records MAX_RECORDS
  --dry-run
  --allow-large-source
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/build_validation_index.py:26
parser.add_argument("--validator", choices=sorted(BUILDERS), required=True)
# src/code_engine/cli/build_validation_index.py:27
parser.add_argument("--source", required=True)
# src/code_engine/cli/build_validation_index.py:28
parser.add_argument("--output-dir", required=True)
# src/code_engine/cli/build_validation_index.py:29
parser.add_argument("--source-database-version")
# src/code_engine/cli/build_validation_index.py:30
parser.add_argument("--max-records", type=int)
# src/code_engine/cli/build_validation_index.py:31
parser.add_argument("--dry-run", action="store_true")
# src/code_engine/cli/build_validation_index.py:32
parser.add_argument("--allow-large-source", action="store_true")
```

### `case_factory`

- **Command**：`python -m code_engine.cli.case_factory`
- **Purpose**：由自然语言生成 case profile 与 frozen search plan。
- **Required arguments**：`parser.add_argument("--case-id", required=True)`；`parser.add_argument("--query", required=True)`
- **Optional arguments**：`parser.add_argument("--case-type", default="conflict_enriched")`；`parser.add_argument("--year-from", type=int)`；`parser.add_argument("--year-to", type=int)`；`parser.add_argument("--output-root", type=Path, default=Path("configs/generated_cases"))`；`parser.add_argument("--api", action=argparse.BooleanOptionalAction, default=False)`；`parser.add_argument("--network", action=argparse.BooleanOptionalAction, default=False)`；`parser.add_argument("--freeze-search-plan", action=argparse.BooleanOptionalAction, default=True)`；`parser.add_argument("--run-readiness", action="store_true")`；`parser.add_argument("--copy-to-configs", action="store_true")`；`parser.add_argument("--overwrite-generated", action="store_true")`；`parser.add_argument("--overwrite-configs", action="store_true")`；`parser.add_argument("--allow-degraded-intake", action="store_true")`；`parser.add_argument("--seed-confidence-threshold", type=float, default=0.6)`；`parser.add_argument("--allow-narrow-discovery-plan", action="store_true")`；`parser.add_argument("--repository-root", type=Path, default=Path("."))`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/case_factory.py](../src/code_engine/cli/case_factory.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.case_factory --help`，exit 0；业务未执行。
- **Execution side effects**：写 generated case 配置、冻结计划与报告；--api 可调用 planner，--network 可联网；overwrite 开关可覆盖。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: case_factory.py [-h] --case-id CASE_ID --query QUERY
                       [--case-type CASE_TYPE] [--year-from YEAR_FROM]
                       [--year-to YEAR_TO] [--output-root OUTPUT_ROOT]
                       [--api | --no-api] [--network | --no-network]
                       [--freeze-search-plan | --no-freeze-search-plan]
                       [--run-readiness] [--copy-to-configs]
                       [--overwrite-generated] [--overwrite-configs]
                       [--allow-degraded-intake]
                       [--seed-confidence-threshold SEED_CONFIDENCE_THRESHOLD]
                       [--allow-narrow-discovery-plan]
                       [--repository-root REPOSITORY_ROOT]

Generate a run_case-compatible case profile and frozen search plan.

options:
  -h, --help            show this help message and exit
  --case-id CASE_ID
  --query QUERY
  --case-type CASE_TYPE
  --year-from YEAR_FROM
  --year-to YEAR_TO
  --output-root OUTPUT_ROOT
  --api, --no-api
  --network, --no-network
  --freeze-search-plan, --no-freeze-search-plan
  --run-readiness
  --copy-to-configs
  --overwrite-generated
  --overwrite-configs
  --allow-degraded-intake
  --seed-confidence-threshold SEED_CONFIDENCE_THRESHOLD
  --allow-narrow-discovery-plan
  --repository-root REPOSITORY_ROOT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/case_factory.py:14
parser.add_argument("--case-id", required=True)
# src/code_engine/cli/case_factory.py:14
parser.add_argument("--query", required=True)
# src/code_engine/cli/case_factory.py:15
parser.add_argument("--case-type", default="conflict_enriched")
# src/code_engine/cli/case_factory.py:16
parser.add_argument("--year-from", type=int)
# src/code_engine/cli/case_factory.py:16
parser.add_argument("--year-to", type=int)
# src/code_engine/cli/case_factory.py:17
parser.add_argument("--output-root", type=Path, default=Path("configs/generated_cases"))
# src/code_engine/cli/case_factory.py:18
parser.add_argument("--api", action=argparse.BooleanOptionalAction, default=False)
# src/code_engine/cli/case_factory.py:19
parser.add_argument("--network", action=argparse.BooleanOptionalAction, default=False)
# src/code_engine/cli/case_factory.py:20
parser.add_argument("--freeze-search-plan", action=argparse.BooleanOptionalAction, default=True)
# src/code_engine/cli/case_factory.py:21
parser.add_argument("--run-readiness", action="store_true")
# src/code_engine/cli/case_factory.py:21
parser.add_argument("--copy-to-configs", action="store_true")
# src/code_engine/cli/case_factory.py:22
parser.add_argument("--overwrite-generated", action="store_true")
# src/code_engine/cli/case_factory.py:22
parser.add_argument("--overwrite-configs", action="store_true")
# src/code_engine/cli/case_factory.py:23
parser.add_argument("--allow-degraded-intake", action="store_true")
# src/code_engine/cli/case_factory.py:24
parser.add_argument("--seed-confidence-threshold", type=float, default=0.6)
# src/code_engine/cli/case_factory.py:25
parser.add_argument("--allow-narrow-discovery-plan", action="store_true")
# src/code_engine/cli/case_factory.py:26
parser.add_argument("--repository-root", type=Path, default=Path("."))
```

### `case_factory_batch`

- **Command**：`python -m code_engine.cli.case_factory_batch`
- **Purpose**：由 seed inventory 生成多个 case 包。
- **Required arguments**：`parser.add_argument("--seed-inventory", type=Path, required=True)`
- **Optional arguments**：`parser.add_argument("--output-root", type=Path, default=Path("configs/generated_cases"))`；`parser.add_argument("--api", action=argparse.BooleanOptionalAction, default=False)`；`parser.add_argument("--network", action=argparse.BooleanOptionalAction, default=False)`；`parser.add_argument("--freeze-search-plan", action=argparse.BooleanOptionalAction, default=True)`；`parser.add_argument("--run-readiness", action="store_true")`；`parser.add_argument("--copy-to-configs", action="store_true")`；`parser.add_argument("--overwrite-generated", action="store_true")`；`parser.add_argument("--overwrite-configs", action="store_true")`；`parser.add_argument("--allow-degraded-intake", action="store_true")`；`parser.add_argument("--allow-narrow-discovery-plan", action="store_true")`；`parser.add_argument("--repository-root", type=Path, default=Path("."))`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/case_factory_batch.py](../src/code_engine/cli/case_factory_batch.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.case_factory_batch --help`，exit 0；业务未执行。
- **Execution side effects**：写 generated case 配置、冻结计划与报告；--api 可调用 planner，--network 可联网；overwrite 开关可覆盖。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: case_factory_batch.py [-h] --seed-inventory SEED_INVENTORY
                             [--output-root OUTPUT_ROOT] [--api | --no-api]
                             [--network | --no-network]
                             [--freeze-search-plan | --no-freeze-search-plan]
                             [--run-readiness] [--copy-to-configs]
                             [--overwrite-generated] [--overwrite-configs]
                             [--allow-degraded-intake]
                             [--allow-narrow-discovery-plan]
                             [--repository-root REPOSITORY_ROOT]

Generate modern case packages from a JSONL or CSV seed inventory.

options:
  -h, --help            show this help message and exit
  --seed-inventory SEED_INVENTORY
  --output-root OUTPUT_ROOT
  --api, --no-api
  --network, --no-network
  --freeze-search-plan, --no-freeze-search-plan
  --run-readiness
  --copy-to-configs
  --overwrite-generated
  --overwrite-configs
  --allow-degraded-intake
  --allow-narrow-discovery-plan
  --repository-root REPOSITORY_ROOT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/case_factory_batch.py:24
parser.add_argument("--seed-inventory", type=Path, required=True)
# src/code_engine/cli/case_factory_batch.py:25
parser.add_argument("--output-root", type=Path, default=Path("configs/generated_cases"))
# src/code_engine/cli/case_factory_batch.py:26
parser.add_argument("--api", action=argparse.BooleanOptionalAction, default=False)
# src/code_engine/cli/case_factory_batch.py:27
parser.add_argument("--network", action=argparse.BooleanOptionalAction, default=False)
# src/code_engine/cli/case_factory_batch.py:28
parser.add_argument("--freeze-search-plan", action=argparse.BooleanOptionalAction, default=True)
# src/code_engine/cli/case_factory_batch.py:29
parser.add_argument("--run-readiness", action="store_true")
# src/code_engine/cli/case_factory_batch.py:29
parser.add_argument("--copy-to-configs", action="store_true")
# src/code_engine/cli/case_factory_batch.py:30
parser.add_argument("--overwrite-generated", action="store_true")
# src/code_engine/cli/case_factory_batch.py:30
parser.add_argument("--overwrite-configs", action="store_true")
# src/code_engine/cli/case_factory_batch.py:31
parser.add_argument("--allow-degraded-intake", action="store_true")
# src/code_engine/cli/case_factory_batch.py:32
parser.add_argument("--allow-narrow-discovery-plan", action="store_true")
# src/code_engine/cli/case_factory_batch.py:33
parser.add_argument("--repository-root", type=Path, default=Path("."))
```

### `case_run_forensic_audit`

- **Command**：`python -m code_engine.cli.case_run_forensic_audit`
- **Purpose**：已有 case bundle/run 取证审计。
- **Required arguments**：`p.add_argument("--case-bundle",required=True)`；`p.add_argument("--source-run",required=True)`；`p.add_argument("--final-run",required=True)`；`p.add_argument("--output-root",required=True)`
- **Optional arguments**：无独立可确认选项或由委托入口处理。
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`NCBI_TOOL`、`NCBI_EMAIL`、`NCBI_API_KEY`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/case_run_forensic_audit.py](../src/code_engine/cli/case_run_forensic_audit.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.case_run_forensic_audit --help`，exit 0；业务未执行。
- **Execution side effects**：读取输入，生成检查/审计/汇总报告；不等于正式科学执行。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: case_run_forensic_audit.py [-h] --case-bundle CASE_BUNDLE --source-run
                                  SOURCE_RUN --final-run FINAL_RUN
                                  --output-root OUTPUT_ROOT

options:
  -h, --help            show this help message and exit
  --case-bundle CASE_BUNDLE
  --source-run SOURCE_RUN
  --final-run FINAL_RUN
  --output-root OUTPUT_ROOT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/case_run_forensic_audit.py:52
p.add_argument("--case-bundle",required=True)
# src/code_engine/cli/case_run_forensic_audit.py:52
p.add_argument("--source-run",required=True)
# src/code_engine/cli/case_run_forensic_audit.py:52
p.add_argument("--final-run",required=True)
# src/code_engine/cli/case_run_forensic_audit.py:52
p.add_argument("--output-root",required=True)
```

### `check_case_readiness`

- **Command**：`python -m code_engine.cli.check_case_readiness`
- **Purpose**：检查 case、计划与验证器 readiness。
- **Required arguments**：`p.add_argument("--case-profile",type=Path,required=True)`；`p.add_argument("--search-plan-file",type=Path,required=True)`
- **Optional arguments**：`p.add_argument("--external-data-root",type=Path,default=Path("data/external"))`；`p.add_argument("--output-root",type=Path,default=Path("readiness_reports"))`；`p.add_argument("--no-write",action="store_true")`；`p.add_argument("--network",action="store_true")`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/check_case_readiness.py](../src/code_engine/cli/check_case_readiness.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.check_case_readiness --help`，exit 0；业务未执行。
- **Execution side effects**：读取输入，生成检查/审计/汇总报告；不等于正式科学执行。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: check_case_readiness.py [-h] --case-profile CASE_PROFILE
                               --search-plan-file SEARCH_PLAN_FILE
                               [--external-data-root EXTERNAL_DATA_ROOT]
                               [--output-root OUTPUT_ROOT] [--no-write]
                               [--network]

Check whether a case can be run safely

options:
  -h, --help            show this help message and exit
  --case-profile CASE_PROFILE
  --search-plan-file SEARCH_PLAN_FILE
  --external-data-root EXTERNAL_DATA_ROOT
  --output-root OUTPUT_ROOT
  --no-write
  --network
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/check_case_readiness.py:9
p.add_argument("--case-profile",type=Path,required=True)
# src/code_engine/cli/check_case_readiness.py:9
p.add_argument("--search-plan-file",type=Path,required=True)
# src/code_engine/cli/check_case_readiness.py:10
p.add_argument("--external-data-root",type=Path,default=Path("data/external"))
# src/code_engine/cli/check_case_readiness.py:10
p.add_argument("--output-root",type=Path,default=Path("readiness_reports"))
# src/code_engine/cli/check_case_readiness.py:10
p.add_argument("--no-write",action="store_true")
# src/code_engine/cli/check_case_readiness.py:11
p.add_argument("--network",action="store_true")
```

### `check_l1_provider`

- **Command**：`python -m code_engine.cli.check_l1_provider`
- **Purpose**：检查 L1 配置；smoke-call 可实际调用模型。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`p.add_argument("--scope",choices=("abstract","fulltext"),default="fulltext")`；`p.add_argument("--api",action="store_true")`；`p.add_argument("--network",action="store_true")`；`p.add_argument("--smoke-call",action="store_true")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`。本模块直接读取：L1_PROVIDER、MODEL_NAME。
- **Source file**：[src/code_engine/cli/check_l1_provider.py](../src/code_engine/cli/check_l1_provider.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.check_l1_provider --help`，exit 0；业务未执行。
- **Execution side effects**：默认检查配置；--smoke-call 与许可组合可付费，不能将模块名视为纯检查。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: check_l1_provider.py [-h] [--scope {abstract,fulltext}] [--api]
                            [--network] [--smoke-call]

options:
  -h, --help            show this help message and exit
  --scope {abstract,fulltext}
  --api
  --network
  --smoke-call
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/check_l1_provider.py:7
p.add_argument("--scope",choices=("abstract","fulltext"),default="fulltext")
# src/code_engine/cli/check_l1_provider.py:7
p.add_argument("--api",action="store_true")
# src/code_engine/cli/check_l1_provider.py:7
p.add_argument("--network",action="store_true")
# src/code_engine/cli/check_l1_provider.py:7
p.add_argument("--smoke-call",action="store_true")
```

### `context_attribution`

- **Command**：`python -m code_engine.cli.context_attribution`
- **Purpose**：旧混合 L4 context attribution 计划/执行/恢复入口，已弃用。
- **Required arguments**：`value.add_argument("--input-run", required=True, type=Path, help="Existing case/run directory.")`；`value.add_argument("--output-run", required=True, type=Path, help="New, non-active output run directory.")`
- **Optional arguments**：`value.add_argument("--mode", choices=("abstract-only", "fulltext-only", "combined"), default="combined")`；`modes.add_argument("--abstract-only", action="store_true", help="Alias for --mode abstract-only.")`；`modes.add_argument("--fulltext-only", action="store_true", help="Alias for --mode fulltext-only.")`；`modes.add_argument("--combined", action="store_true", help="Alias for --mode combined.")`；`value.add_argument("--domain-profiles", default="generic,biomedical", help="Comma-separated, composable profiles.")`；`value.add_argument("--candidate-pair-allowlist", type=Path)`；`value.add_argument("--purpose", choices=("smoke", "complete"), default="smoke",                        help="Representative partial smoke plan or complete candidate coverage.")`；`value.add_argument("--smoke-pair-count", type=int, default=5,                        help="Deterministic representative pair target for smoke purpose.")`；`value.add_argument("--max-extraction-calls", type=int, default=50)`；`value.add_argument("--max-comparison-calls", type=int, default=50)`；`value.add_argument("--provider", choices=("deepseek",),                        help="Advanced override; defaults to the shared L1 provider configuration.")`；`value.add_argument("--model", help="Advanced override; defaults to the shared L1 model configuration.")`；`value.add_argument("--thinking-mode", choices=("enabled", "disabled", "provider_default"),                        help="Advanced override; defaults to the Fulltext L1 thinking configuration.")`；`value.add_argument("--execute", action="store_true", help="Execute cached/fixture work. Still no API unless --api is also set.")`；`value.add_argument("--api", action="store_true", help="Permit provider calls; requires --execute.")`；`value.add_argument("--resume", action="store_true")`；`value.add_argument("--cached-only", action="store_true")`；`value.add_argument("--fixture-responses", type=Path, help="Offline extraction/pair response JSON.")`；`value.add_argument("--registry-version", help="Exact immutable registry version.")`；`value.add_argument("--registry-path", type=Path, help="Explicit registered path; version/path must match.")`；`value.add_argument("--registry-content-sha256", help="Expected registry content hash; mismatch fails closed.")`；`value.add_argument(         "--offline-revalidate-from", type=Path,         help="Revalidate parsed extraction payloads from an existing run with zero provider/network calls.",     )`；`value.add_argument(         "--paid-payload-offline-revalidation", action="store_true",         help="Run the allowlisted v6/v2 paid parsed payload through v7/v3 contracts with zero API calls.",     )`；`value.add_argument(         "--recovery-source-run", type=Path,         help="Paid/source run whose immutable artifacts are classified for recovery.",     )`；`value.add_argument(         "--recovery-mode", choices=("offline-only", "targeted-provider"),         help="Create an explicit v1 recovery plan; this command is plan-only.",     )`；`value.add_argument(         "--include-schema-rejected-regeneration", action="store_true",         help="Explicitly opt the complete schema-rejected observation into a targeted provider plan.",     )`；`value.add_argument("--no-activation", action="store_true", default=True,                        help="Required safety posture; this CLI never changes an active pointer.")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/context_attribution.py](../src/code_engine/cli/context_attribution.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.context_attribution --help`，exit 0；业务未执行。
- **Execution side effects**：写非 active run；execute/api 可模型调用；cached/offline recovery 写产物；不会通过此 CLI activation。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: context_attribution.py [-h] --input-run INPUT_RUN --output-run
                              OUTPUT_RUN
                              [--mode {abstract-only,fulltext-only,combined}]
                              [--abstract-only | --fulltext-only | --combined]
                              [--domain-profiles DOMAIN_PROFILES]
                              [--candidate-pair-allowlist CANDIDATE_PAIR_ALLOWLIST]
                              [--purpose {smoke,complete}]
                              [--smoke-pair-count SMOKE_PAIR_COUNT]
                              [--max-extraction-calls MAX_EXTRACTION_CALLS]
                              [--max-comparison-calls MAX_COMPARISON_CALLS]
                              [--provider {deepseek}] [--model MODEL]
                              [--thinking-mode {enabled,disabled,provider_default}]
                              [--execute] [--api] [--resume] [--cached-only]
                              [--fixture-responses FIXTURE_RESPONSES]
                              [--registry-version REGISTRY_VERSION]
                              [--registry-path REGISTRY_PATH]
                              [--registry-content-sha256 REGISTRY_CONTENT_SHA256]
                              [--offline-revalidate-from OFFLINE_REVALIDATE_FROM]
                              [--paid-payload-offline-revalidation]
                              [--recovery-source-run RECOVERY_SOURCE_RUN]
                              [--recovery-mode {offline-only,targeted-provider}]
                              [--include-schema-rejected-regeneration]
                              [--no-activation]

Plan or run evidence-grounded two-stage L4 context attribution.

options:
  -h, --help            show this help message and exit
  --input-run INPUT_RUN
                        Existing case/run directory.
  --output-run OUTPUT_RUN
                        New, non-active output run directory.
  --mode {abstract-only,fulltext-only,combined}
  --abstract-only       Alias for --mode abstract-only.
  --fulltext-only       Alias for --mode fulltext-only.
  --combined            Alias for --mode combined.
  --domain-profiles DOMAIN_PROFILES
                        Comma-separated, composable profiles.
  --candidate-pair-allowlist CANDIDATE_PAIR_ALLOWLIST
  --purpose {smoke,complete}
                        Representative partial smoke plan or complete
                        candidate coverage.
  --smoke-pair-count SMOKE_PAIR_COUNT
                        Deterministic representative pair target for smoke
                        purpose.
  --max-extraction-calls MAX_EXTRACTION_CALLS
  --max-comparison-calls MAX_COMPARISON_CALLS
  --provider {deepseek}
                        Advanced override; defaults to the shared L1 provider
                        configuration.
  --model MODEL         Advanced override; defaults to the shared L1 model
                        configuration.
  --thinking-mode {enabled,disabled,provider_default}
                        Advanced override; defaults to the Fulltext L1
                        thinking configuration.
  --execute             Execute cached/fixture work. Still no API unless --api
                        is also set.
  --api                 Permit provider calls; requires --execute.
  --resume
  --cached-only
  --fixture-responses FIXTURE_RESPONSES
                        Offline extraction/pair response JSON.
  --registry-version REGISTRY_VERSION
                        Exact immutable registry version.
  --registry-path REGISTRY_PATH
                        Explicit registered path; version/path must match.
  --registry-content-sha256 REGISTRY_CONTENT_SHA256
                        Expected registry content hash; mismatch fails closed.
  --offline-revalidate-from OFFLINE_REVALIDATE_FROM
                        Revalidate parsed extraction payloads from an existing
                        run with zero provider/network calls.
  --paid-payload-offline-revalidation
                        Run the allowlisted v6/v2 paid parsed payload through
                        v7/v3 contracts with zero API calls.
  --recovery-source-run RECOVERY_SOURCE_RUN
                        Paid/source run whose immutable artifacts are
                        classified for recovery.
  --recovery-mode {offline-only,targeted-provider}
                        Create an explicit v1 recovery plan; this command is
                        plan-only.
  --include-schema-rejected-regeneration
                        Explicitly opt the complete schema-rejected
                        observation into a targeted provider plan.
  --no-activation       Required safety posture; this CLI never changes an
                        active pointer.
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/context_attribution.py:25
value.add_argument("--input-run", required=True, type=Path, help="Existing case/run directory.")
# src/code_engine/cli/context_attribution.py:26
value.add_argument("--output-run", required=True, type=Path, help="New, non-active output run directory.")
# src/code_engine/cli/context_attribution.py:27
value.add_argument("--mode", choices=("abstract-only", "fulltext-only", "combined"), default="combined")
# src/code_engine/cli/context_attribution.py:29
modes.add_argument("--abstract-only", action="store_true", help="Alias for --mode abstract-only.")
# src/code_engine/cli/context_attribution.py:30
modes.add_argument("--fulltext-only", action="store_true", help="Alias for --mode fulltext-only.")
# src/code_engine/cli/context_attribution.py:31
modes.add_argument("--combined", action="store_true", help="Alias for --mode combined.")
# src/code_engine/cli/context_attribution.py:32
value.add_argument("--domain-profiles", default="generic,biomedical", help="Comma-separated, composable profiles.")
# src/code_engine/cli/context_attribution.py:33
value.add_argument("--candidate-pair-allowlist", type=Path)
# src/code_engine/cli/context_attribution.py:34
value.add_argument("--purpose", choices=("smoke", "complete"), default="smoke",
                       help="Representative partial smoke plan or complete candidate coverage.")
# src/code_engine/cli/context_attribution.py:36
value.add_argument("--smoke-pair-count", type=int, default=5,
                       help="Deterministic representative pair target for smoke purpose.")
# src/code_engine/cli/context_attribution.py:38
value.add_argument("--max-extraction-calls", type=int, default=50)
# src/code_engine/cli/context_attribution.py:39
value.add_argument("--max-comparison-calls", type=int, default=50)
# src/code_engine/cli/context_attribution.py:40
value.add_argument("--provider", choices=("deepseek",),
                       help="Advanced override; defaults to the shared L1 provider configuration.")
# src/code_engine/cli/context_attribution.py:42
value.add_argument("--model", help="Advanced override; defaults to the shared L1 model configuration.")
# src/code_engine/cli/context_attribution.py:43
value.add_argument("--thinking-mode", choices=("enabled", "disabled", "provider_default"),
                       help="Advanced override; defaults to the Fulltext L1 thinking configuration.")
# src/code_engine/cli/context_attribution.py:45
value.add_argument("--execute", action="store_true", help="Execute cached/fixture work. Still no API unless --api is also set.")
# src/code_engine/cli/context_attribution.py:46
value.add_argument("--api", action="store_true", help="Permit provider calls; requires --execute.")
# src/code_engine/cli/context_attribution.py:47
value.add_argument("--resume", action="store_true")
# src/code_engine/cli/context_attribution.py:48
value.add_argument("--cached-only", action="store_true")
# src/code_engine/cli/context_attribution.py:49
value.add_argument("--fixture-responses", type=Path, help="Offline extraction/pair response JSON.")
# src/code_engine/cli/context_attribution.py:50
value.add_argument("--registry-version", help="Exact immutable registry version.")
# src/code_engine/cli/context_attribution.py:51
value.add_argument("--registry-path", type=Path, help="Explicit registered path; version/path must match.")
# src/code_engine/cli/context_attribution.py:52
value.add_argument("--registry-content-sha256", help="Expected registry content hash; mismatch fails closed.")
# src/code_engine/cli/context_attribution.py:53
value.add_argument(
        "--offline-revalidate-from", type=Path,
        help="Revalidate parsed extraction payloads from an existing run with zero provider/network calls.",
    )
# src/code_engine/cli/context_attribution.py:57
value.add_argument(
        "--paid-payload-offline-revalidation", action="store_true",
        help="Run the allowlisted v6/v2 paid parsed payload through v7/v3 contracts with zero API calls.",
    )
# src/code_engine/cli/context_attribution.py:61
value.add_argument(
        "--recovery-source-run", type=Path,
        help="Paid/source run whose immutable artifacts are classified for recovery.",
    )
# src/code_engine/cli/context_attribution.py:65
value.add_argument(
        "--recovery-mode", choices=("offline-only", "targeted-provider"),
        help="Create an explicit v1 recovery plan; this command is plan-only.",
    )
# src/code_engine/cli/context_attribution.py:69
value.add_argument(
        "--include-schema-rejected-regeneration", action="store_true",
        help="Explicitly opt the complete schema-rejected observation into a targeted provider plan.",
    )
# src/code_engine/cli/context_attribution.py:73
value.add_argument("--no-activation", action="store_true", default=True,
                       help="Required safety posture; this CLI never changes an active pointer.")
```

### `export_case_bundle`

- **Command**：`python -m code_engine.cli.export_case_bundle`
- **Purpose**：从 final run 导出可交付 case bundle。
- **Required arguments**：`p.add_argument("--final-run",type=Path,required=True)`；`p.add_argument("--case-profile",type=Path,required=True)`
- **Optional arguments**：`p.add_argument("--output-root",type=Path,default=Path("case_bundles"))`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/export_case_bundle.py](../src/code_engine/cli/export_case_bundle.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.export_case_bundle --help`，exit 0；业务未执行。
- **Execution side effects**：读取 final run 与 profile，写 case bundle/manifest。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: export_case_bundle.py [-h] --final-run FINAL_RUN --case-profile
                             CASE_PROFILE [--output-root OUTPUT_ROOT]

options:
  -h, --help            show this help message and exit
  --final-run FINAL_RUN
  --case-profile CASE_PROFILE
  --output-root OUTPUT_ROOT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/export_case_bundle.py:114
p.add_argument("--final-run",type=Path,required=True)
# src/code_engine/cli/export_case_bundle.py:114
p.add_argument("--case-profile",type=Path,required=True)
# src/code_engine/cli/export_case_bundle.py:114
p.add_argument("--output-root",type=Path,default=Path("case_bundles"))
```

### `external_api_smoke_test`

- **Command**：`python -m code_engine.cli.external_api_smoke_test`
- **Purpose**：验证外部数据库 API，联网需显式开关。
- **Required arguments**：`p.add_argument('--registry',required=True)`；`p.add_argument('--output-root',required=True)`
- **Optional arguments**：`p.add_argument('--network',action='store_true')`；`p.add_argument('--no-network',action='store_true')`；`p.add_argument('--case-profile')`；`p.add_argument('--validators')`；`p.add_argument('--timeout-seconds',type=float,default=20)`；`p.add_argument('--max-retries',type=int,default=1)`；`p.add_argument('--json',action='store_true')`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/external_api_smoke_test.py](../src/code_engine/cli/external_api_smoke_test.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.external_api_smoke_test --help`，exit 0；业务未执行。
- **Execution side effects**：写外部 API smoke 报告；--network 才允许实际请求。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: external_api_smoke_test.py [-h] --registry REGISTRY --output-root
                                  OUTPUT_ROOT [--network] [--no-network]
                                  [--case-profile CASE_PROFILE]
                                  [--validators VALIDATORS]
                                  [--timeout-seconds TIMEOUT_SECONDS]
                                  [--max-retries MAX_RETRIES] [--json]

options:
  -h, --help            show this help message and exit
  --registry REGISTRY
  --output-root OUTPUT_ROOT
  --network
  --no-network
  --case-profile CASE_PROFILE
  --validators VALIDATORS
  --timeout-seconds TIMEOUT_SECONDS
  --max-retries MAX_RETRIES
  --json
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/external_api_smoke_test.py:6
p.add_argument('--registry',required=True)
# src/code_engine/cli/external_api_smoke_test.py:6
p.add_argument('--output-root',required=True)
# src/code_engine/cli/external_api_smoke_test.py:6
p.add_argument('--network',action='store_true')
# src/code_engine/cli/external_api_smoke_test.py:6
p.add_argument('--no-network',action='store_true')
# src/code_engine/cli/external_api_smoke_test.py:6
p.add_argument('--case-profile')
# src/code_engine/cli/external_api_smoke_test.py:6
p.add_argument('--validators')
# src/code_engine/cli/external_api_smoke_test.py:6
p.add_argument('--timeout-seconds',type=float,default=20)
# src/code_engine/cli/external_api_smoke_test.py:6
p.add_argument('--max-retries',type=int,default=1)
# src/code_engine/cli/external_api_smoke_test.py:6
p.add_argument('--json',action='store_true')
```

### `extract`

- **Command**：`python -m code_engine.cli.extract`
- **Purpose**：受保护的 L1 抽取/legacy wrapper。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`parser.add_argument("--text", default="", help="Fixture/chunk text used for prompt compilation.")`；`parser.add_argument("--paper-id", default="DRY_RUN")`；`parser.add_argument("--chunk-id", default="chunk_0")`；`parser.add_argument("--chunk-index", type=int, default=0)`；`parser.add_argument("--domain", choices=("general_biomedical", "neuropharmacology", "drug_target_binding", "pathway_biology", "clinical_outcome", "protein_interaction"))`；`parser.add_argument("--auto-domain", action="store_true")`；`parser.add_argument("--prompt-profile", choices=("general_biomedical", "neuropharmacology", "general_biomedical_l1_v2", "neuropharmacology_l1_v2", "neuropharmacology_ketamine_l1_v2_1", "drug_target_binding_l1_v2", "pathway_biology_l1_v2", "clinical_outcome_l1_v2", "protein_interaction_l1_v2"))`；`parser.add_argument("--prompt-version", default="2.1")`；`parser.add_argument("--pilot-profile", choices=("ketamine",))`；`parser.add_argument("--schema-version", default=DEFAULT_L1_SCHEMA_VERSION)`；`parser.add_argument("--model-name", default=DEFAULT_L1_MODEL_NAME)`；`parser.add_argument("--model-family", default=DEFAULT_L1_MODEL_FAMILY)`；`parser.add_argument("--cache-path", default="data/index/llm_cache_index.json")`；`parser.add_argument("--dry-run", action="store_true", default=True)`；`parser.add_argument("--no-api", action="store_true")`；`parser.add_argument("--execute", action="store_true")`；`parser.add_argument("--api", action="store_true")`；`parser.add_argument("--repository-root", default=".")`；`parser.add_argument("--allow-legacy-l1-reuse", action="store_true")`；`parser.add_argument("--experimental-temperature-schedule", action="store_true")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/extract.py](../src/code_engine/cli/extract.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.extract --help`，exit 0；业务未执行。
- **Execution side effects**：按模式生成计划/获取/抽取/报告/cache；execute/api/network/legacy 许可可联网付费；不是通用无副作用查询。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: extract.py [-h] [--text TEXT] [--paper-id PAPER_ID]
                  [--chunk-id CHUNK_ID] [--chunk-index CHUNK_INDEX]
                  [--domain {general_biomedical,neuropharmacology,drug_target_binding,pathway_biology,clinical_outcome,protein_interaction}]
                  [--auto-domain]
                  [--prompt-profile {general_biomedical,neuropharmacology,general_biomedical_l1_v2,neuropharmacology_l1_v2,neuropharmacology_ketamine_l1_v2_1,drug_target_binding_l1_v2,pathway_biology_l1_v2,clinical_outcome_l1_v2,protein_interaction_l1_v2}]
                  [--prompt-version PROMPT_VERSION]
                  [--pilot-profile {ketamine}]
                  [--schema-version SCHEMA_VERSION] [--model-name MODEL_NAME]
                  [--model-family MODEL_FAMILY] [--cache-path CACHE_PATH]
                  [--dry-run] [--no-api] [--execute] [--api]
                  [--repository-root REPOSITORY_ROOT]
                  [--allow-legacy-l1-reuse]
                  [--experimental-temperature-schedule]

Build an L1 v2 extraction plan without implicit API calls.

options:
  -h, --help            show this help message and exit
  --text TEXT           Fixture/chunk text used for prompt compilation.
  --paper-id PAPER_ID
  --chunk-id CHUNK_ID
  --chunk-index CHUNK_INDEX
  --domain {general_biomedical,neuropharmacology,drug_target_binding,pathway_biology,clinical_outcome,protein_interaction}
  --auto-domain
  --prompt-profile {general_biomedical,neuropharmacology,general_biomedical_l1_v2,neuropharmacology_l1_v2,neuropharmacology_ketamine_l1_v2_1,drug_target_binding_l1_v2,pathway_biology_l1_v2,clinical_outcome_l1_v2,protein_interaction_l1_v2}
  --prompt-version PROMPT_VERSION
  --pilot-profile {ketamine}
  --schema-version SCHEMA_VERSION
  --model-name MODEL_NAME
  --model-family MODEL_FAMILY
  --cache-path CACHE_PATH
  --dry-run
  --no-api
  --execute
  --api
  --repository-root REPOSITORY_ROOT
  --allow-legacy-l1-reuse
  --experimental-temperature-schedule
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/extract.py:19
parser.add_argument("--text", default="", help="Fixture/chunk text used for prompt compilation.")
# src/code_engine/cli/extract.py:20
parser.add_argument("--paper-id", default="DRY_RUN")
# src/code_engine/cli/extract.py:21
parser.add_argument("--chunk-id", default="chunk_0")
# src/code_engine/cli/extract.py:22
parser.add_argument("--chunk-index", type=int, default=0)
# src/code_engine/cli/extract.py:23
parser.add_argument("--domain", choices=("general_biomedical", "neuropharmacology", "drug_target_binding", "pathway_biology", "clinical_outcome", "protein_interaction"))
# src/code_engine/cli/extract.py:24
parser.add_argument("--auto-domain", action="store_true")
# src/code_engine/cli/extract.py:25
parser.add_argument("--prompt-profile", choices=("general_biomedical", "neuropharmacology", "general_biomedical_l1_v2", "neuropharmacology_l1_v2", "neuropharmacology_ketamine_l1_v2_1", "drug_target_binding_l1_v2", "pathway_biology_l1_v2", "clinical_outcome_l1_v2", "protein_interaction_l1_v2"))
# src/code_engine/cli/extract.py:26
parser.add_argument("--prompt-version", default="2.1")
# src/code_engine/cli/extract.py:27
parser.add_argument("--pilot-profile", choices=("ketamine",))
# src/code_engine/cli/extract.py:28
parser.add_argument("--schema-version", default=DEFAULT_L1_SCHEMA_VERSION)
# src/code_engine/cli/extract.py:29
parser.add_argument("--model-name", default=DEFAULT_L1_MODEL_NAME)
# src/code_engine/cli/extract.py:30
parser.add_argument("--model-family", default=DEFAULT_L1_MODEL_FAMILY)
# src/code_engine/cli/extract.py:31
parser.add_argument("--cache-path", default="data/index/llm_cache_index.json")
# src/code_engine/cli/extract.py:32
parser.add_argument("--dry-run", action="store_true", default=True)
# src/code_engine/cli/extract.py:33
parser.add_argument("--no-api", action="store_true")
# src/code_engine/cli/extract.py:34
parser.add_argument("--execute", action="store_true")
# src/code_engine/cli/extract.py:35
parser.add_argument("--api", action="store_true")
# src/code_engine/cli/extract.py:36
parser.add_argument("--repository-root", default=".")
# src/code_engine/cli/extract.py:37
parser.add_argument("--allow-legacy-l1-reuse", action="store_true")
# src/code_engine/cli/extract.py:38
parser.add_argument("--experimental-temperature-schedule", action="store_true")
```

### `fulltext_bridge_replay`

- **Command**：`python -m code_engine.cli.fulltext_bridge_replay`
- **Purpose**：已有 run 的 OA bridge、下载、全文 L1。
- **Required arguments**：`parser.add_argument("--case-id", required=True)`；`parser.add_argument("--source-run", required=True, type=Path)`
- **Optional arguments**：`output.add_argument("--output-run", type=Path)`；`output.add_argument("--output-root", type=Path)`；`parser.add_argument("--output-suffix")`；`parser.add_argument("--network", action="store_true")`；`parser.add_argument("--api", action="store_true")`；`parser.add_argument("--open-access-required", action="store_true", default=True)`；`parser.add_argument("--overwrite", action="store_true")`；`parser.add_argument("--fulltext-max-papers", type=int, default=20)`；`parser.add_argument("--fulltext-max-sections-per-paper", type=int, default=12)`；`parser.add_argument("--fulltext-max-chunks-per-paper", type=int, default=24)`；`parser.add_argument("--fulltext-max-chars-per-chunk", type=int, default=6000)`；`parser.add_argument("--fulltext-max-total-chunks", type=int, default=200)`；`parser.add_argument("--fulltext-l1-read-timeout-seconds", type=float, default=240)`；`parser.add_argument("--fulltext-l1-max-retries", type=int, default=1)`；`parser.add_argument("--fulltext-l1-max-tokens", type=int)`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`NCBI_TOOL`、`NCBI_EMAIL`、`NCBI_API_KEY`、`FULLTEXT_L1_V2_MAX_TOKENS`。本模块直接读取：L1_PROVIDER、MODEL_NAME。
- **Source file**：[src/code_engine/cli/fulltext_bridge_replay.py](../src/code_engine/cli/fulltext_bridge_replay.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.fulltext_bridge_replay --help`，exit 0；业务未执行。
- **Execution side effects**：新建/复制 replay run；network 下载 OA；api 调 L1；overwrite 可删除旧目标；限额同时作用下载选择与 L1。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: fulltext_bridge_replay.py [-h] --case-id CASE_ID --source-run
                                 SOURCE_RUN
                                 [--output-run OUTPUT_RUN | --output-root OUTPUT_ROOT]
                                 [--output-suffix OUTPUT_SUFFIX] [--network]
                                 [--api] [--open-access-required]
                                 [--overwrite]
                                 [--fulltext-max-papers FULLTEXT_MAX_PAPERS]
                                 [--fulltext-max-sections-per-paper FULLTEXT_MAX_SECTIONS_PER_PAPER]
                                 [--fulltext-max-chunks-per-paper FULLTEXT_MAX_CHUNKS_PER_PAPER]
                                 [--fulltext-max-chars-per-chunk FULLTEXT_MAX_CHARS_PER_CHUNK]
                                 [--fulltext-max-total-chunks FULLTEXT_MAX_TOTAL_CHUNKS]
                                 [--fulltext-l1-read-timeout-seconds FULLTEXT_L1_READ_TIMEOUT_SECONDS]
                                 [--fulltext-l1-max-retries FULLTEXT_L1_MAX_RETRIES]
                                 [--fulltext-l1-max-tokens FULLTEXT_L1_MAX_TOKENS]

Run only fulltext candidate bridge, PMC OA retrieval, and fulltext L1 from an
existing run.

options:
  -h, --help            show this help message and exit
  --case-id CASE_ID
  --source-run SOURCE_RUN
  --output-run OUTPUT_RUN
  --output-root OUTPUT_ROOT
  --output-suffix OUTPUT_SUFFIX
  --network
  --api
  --open-access-required
  --overwrite
  --fulltext-max-papers FULLTEXT_MAX_PAPERS
  --fulltext-max-sections-per-paper FULLTEXT_MAX_SECTIONS_PER_PAPER
  --fulltext-max-chunks-per-paper FULLTEXT_MAX_CHUNKS_PER_PAPER
  --fulltext-max-chars-per-chunk FULLTEXT_MAX_CHARS_PER_CHUNK
  --fulltext-max-total-chunks FULLTEXT_MAX_TOTAL_CHUNKS
  --fulltext-l1-read-timeout-seconds FULLTEXT_L1_READ_TIMEOUT_SECONDS
  --fulltext-l1-max-retries FULLTEXT_L1_MAX_RETRIES
  --fulltext-l1-max-tokens FULLTEXT_L1_MAX_TOKENS
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/fulltext_bridge_replay.py:194
parser.add_argument("--case-id", required=True)
# src/code_engine/cli/fulltext_bridge_replay.py:195
parser.add_argument("--source-run", required=True, type=Path)
# src/code_engine/cli/fulltext_bridge_replay.py:197
output.add_argument("--output-run", type=Path)
# src/code_engine/cli/fulltext_bridge_replay.py:198
output.add_argument("--output-root", type=Path)
# src/code_engine/cli/fulltext_bridge_replay.py:199
parser.add_argument("--output-suffix")
# src/code_engine/cli/fulltext_bridge_replay.py:200
parser.add_argument("--network", action="store_true")
# src/code_engine/cli/fulltext_bridge_replay.py:201
parser.add_argument("--api", action="store_true")
# src/code_engine/cli/fulltext_bridge_replay.py:202
parser.add_argument("--open-access-required", action="store_true", default=True)
# src/code_engine/cli/fulltext_bridge_replay.py:203
parser.add_argument("--overwrite", action="store_true")
# src/code_engine/cli/fulltext_bridge_replay.py:204
parser.add_argument("--fulltext-max-papers", type=int, default=20)
# src/code_engine/cli/fulltext_bridge_replay.py:205
parser.add_argument("--fulltext-max-sections-per-paper", type=int, default=12)
# src/code_engine/cli/fulltext_bridge_replay.py:206
parser.add_argument("--fulltext-max-chunks-per-paper", type=int, default=24)
# src/code_engine/cli/fulltext_bridge_replay.py:207
parser.add_argument("--fulltext-max-chars-per-chunk", type=int, default=6000)
# src/code_engine/cli/fulltext_bridge_replay.py:208
parser.add_argument("--fulltext-max-total-chunks", type=int, default=200)
# src/code_engine/cli/fulltext_bridge_replay.py:209
parser.add_argument("--fulltext-l1-read-timeout-seconds", type=float, default=240)
# src/code_engine/cli/fulltext_bridge_replay.py:210
parser.add_argument("--fulltext-l1-max-retries", type=int, default=1)
# src/code_engine/cli/fulltext_bridge_replay.py:211
parser.add_argument("--fulltext-l1-max-tokens", type=int)
```

### `fulltext_l1_failed_block_recovery`

- **Command**：`python -m code_engine.cli.fulltext_l1_failed_block_recovery`
- **Purpose**：全文失败块恢复，保留已成功部分。
- **Required arguments**：`parser.add_argument("--run-dir",type=Path,required=True)`
- **Optional arguments**：`parser.add_argument("--output-run",type=Path)`；`parser.add_argument("--execute",action="store_true")`；`parser.add_argument("--api",action="store_true")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`FULLTEXT_L1_V2_MAX_TOKENS`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/fulltext_l1_failed_block_recovery.py](../src/code_engine/cli/fulltext_l1_failed_block_recovery.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.fulltext_l1_failed_block_recovery --help`，exit 0；业务未执行。
- **Execution side effects**：写恢复 run/执行记录；按 API/网络参数可重试 provider，不是统一 cancel/resume。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: fulltext_l1_failed_block_recovery.py [-h] --run-dir RUN_DIR
                                            [--output-run OUTPUT_RUN]
                                            [--execute] [--api]

Plan or explicitly execute the frozen two-block Fulltext L1 recovery.

options:
  -h, --help            show this help message and exit
  --run-dir RUN_DIR
  --output-run OUTPUT_RUN
  --execute
  --api
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/fulltext_l1_failed_block_recovery.py:13
parser.add_argument("--run-dir",type=Path,required=True)
# src/code_engine/cli/fulltext_l1_failed_block_recovery.py:14
parser.add_argument("--output-run",type=Path)
# src/code_engine/cli/fulltext_l1_failed_block_recovery.py:15
parser.add_argument("--execute",action="store_true")
# src/code_engine/cli/fulltext_l1_failed_block_recovery.py:16
parser.add_argument("--api",action="store_true")
```

### `fulltext_l1_v2_offline_recovery`

- **Command**：`python -m code_engine.cli.fulltext_l1_v2_offline_recovery`
- **Purpose**：历史全文 raw response 离线恢复。
- **Required arguments**：`parser.add_argument("--run-dir", required=True, type=Path)`
- **Optional arguments**：`parser.add_argument("--max-tokens", type=int)`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`FULLTEXT_L1_V2_MAX_TOKENS`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/fulltext_l1_v2_offline_recovery.py](../src/code_engine/cli/fulltext_l1_v2_offline_recovery.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.fulltext_l1_v2_offline_recovery --help`，exit 0；业务未执行。
- **Execution side effects**：读取既存 provider raw response，离线写恢复产物；不新调模型。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: fulltext_l1_v2_offline_recovery.py [-h] --run-dir RUN_DIR
                                          [--max-tokens MAX_TOKENS]

Recover paid Fulltext L1 v2 raw responses without API or network access.

options:
  -h, --help            show this help message and exit
  --run-dir RUN_DIR
  --max-tokens MAX_TOKENS
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/fulltext_l1_v2_offline_recovery.py:14
parser.add_argument("--run-dir", required=True, type=Path)
# src/code_engine/cli/fulltext_l1_v2_offline_recovery.py:15
parser.add_argument("--max-tokens", type=int)
```

### `fulltext_l1_v2_provider_smoke_test`

- **Command**：`python -m code_engine.cli.fulltext_l1_v2_provider_smoke_test`
- **Purpose**：v2 provider 计划或真实 smoke。
- **Required arguments**：`parser.add_argument("--run-dir", required=True, type=Path)`
- **Optional arguments**：`mode.add_argument("--plan-only", action="store_true", help="Offline default: write audit and planning artifacts only.")`；`mode.add_argument("--execute", action="store_true", help="Execute only the saved 12-block smoke manifest.")`；`parser.add_argument("--api", action="store_true", help="Second authorization required with --execute.")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`FULLTEXT_L1_V2_MAX_TOKENS`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/fulltext_l1_v2_provider_smoke_test.py](../src/code_engine/cli/fulltext_l1_v2_provider_smoke_test.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.fulltext_l1_v2_provider_smoke_test --help`，exit 0；业务未执行。
- **Execution side effects**：plan 或 smoke 写产物；--execute --api --network 可真实付费调用。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: fulltext_l1_v2_provider_smoke_test.py [-h] --run-dir RUN_DIR
                                             [--plan-only | --execute] [--api]

Audit and plan a bounded Fulltext L1 v2 provider smoke test.

options:
  -h, --help         show this help message and exit
  --run-dir RUN_DIR
  --plan-only        Offline default: write audit and planning artifacts only.
  --execute          Execute only the saved 12-block smoke manifest.
  --api              Second authorization required with --execute.
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/fulltext_l1_v2_provider_smoke_test.py:13
parser.add_argument("--run-dir", required=True, type=Path)
# src/code_engine/cli/fulltext_l1_v2_provider_smoke_test.py:15
mode.add_argument("--plan-only", action="store_true", help="Offline default: write audit and planning artifacts only.")
# src/code_engine/cli/fulltext_l1_v2_provider_smoke_test.py:16
mode.add_argument("--execute", action="store_true", help="Execute only the saved 12-block smoke manifest.")
# src/code_engine/cli/fulltext_l1_v2_provider_smoke_test.py:17
parser.add_argument("--api", action="store_true", help="Second authorization required with --execute.")
```

### `fulltext_l1_v2_smoke_offline_reparse`

- **Command**：`python -m code_engine.cli.fulltext_l1_v2_smoke_offline_reparse`
- **Purpose**：对既存 v2 smoke raw response 离线再解析。
- **Required arguments**：`parser.add_argument("--run-dir", required=True, type=Path)`
- **Optional arguments**：无独立可确认选项或由委托入口处理。
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`FULLTEXT_L1_V2_MAX_TOKENS`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/fulltext_l1_v2_smoke_offline_reparse.py](../src/code_engine/cli/fulltext_l1_v2_smoke_offline_reparse.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.fulltext_l1_v2_smoke_offline_reparse --help`，exit 0；业务未执行。
- **Execution side effects**：读取既存 provider raw response，离线写恢复产物；不新调模型。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: fulltext_l1_v2_smoke_offline_reparse.py [-h] --run-dir RUN_DIR

Offline Draft-to-Formal reparse of saved Fulltext L1 v2 smoke responses.

options:
  -h, --help         show this help message and exit
  --run-dir RUN_DIR
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/fulltext_l1_v2_smoke_offline_reparse.py:13
parser.add_argument("--run-dir", required=True, type=Path)
```

### `fulltext_l1_v3_provider_smoke_test`

- **Command**：`python -m code_engine.cli.fulltext_l1_v3_provider_smoke_test`
- **Purpose**：v3 provider 计划或真实 smoke。
- **Required arguments**：`parser.add_argument("--run-dir", required=True, type=Path)`
- **Optional arguments**：`mode.add_argument("--plan-only", action="store_true", help="Offline default: write only the v3 manifest and preflight.")`；`mode.add_argument("--execute", action="store_true", help="Execute only the frozen five-block v3 manifest.")`；`parser.add_argument("--api", action="store_true", help="Second authorization required with --execute.")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`FULLTEXT_L1_V2_MAX_TOKENS`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/fulltext_l1_v3_provider_smoke_test.py](../src/code_engine/cli/fulltext_l1_v3_provider_smoke_test.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.fulltext_l1_v3_provider_smoke_test --help`，exit 0；业务未执行。
- **Execution side effects**：plan 或 smoke 写产物；--execute --api --network 可真实付费调用。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: fulltext_l1_v3_provider_smoke_test.py [-h] --run-dir RUN_DIR
                                             [--plan-only | --execute] [--api]

Audit and plan the frozen five-block Fulltext L1 v3 provider smoke.

options:
  -h, --help         show this help message and exit
  --run-dir RUN_DIR
  --plan-only        Offline default: write only the v3 manifest and
                     preflight.
  --execute          Execute only the frozen five-block v3 manifest.
  --api              Second authorization required with --execute.
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/fulltext_l1_v3_provider_smoke_test.py:13
parser.add_argument("--run-dir", required=True, type=Path)
# src/code_engine/cli/fulltext_l1_v3_provider_smoke_test.py:15
mode.add_argument("--plan-only", action="store_true", help="Offline default: write only the v3 manifest and preflight.")
# src/code_engine/cli/fulltext_l1_v3_provider_smoke_test.py:16
mode.add_argument("--execute", action="store_true", help="Execute only the frozen five-block v3 manifest.")
# src/code_engine/cli/fulltext_l1_v3_provider_smoke_test.py:17
parser.add_argument("--api", action="store_true", help="Second authorization required with --execute.")
```

### `fulltext_l1_v3_smoke_offline_rehydrate`

- **Command**：`python -m code_engine.cli.fulltext_l1_v3_smoke_offline_rehydrate`
- **Purpose**：既存 v3 raw response 离线 hydrate。
- **Required arguments**：`parser.add_argument("--run-dir", type=Path, required=True)`
- **Optional arguments**：无独立可确认选项或由委托入口处理。
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`FULLTEXT_L1_V2_MAX_TOKENS`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/fulltext_l1_v3_smoke_offline_rehydrate.py](../src/code_engine/cli/fulltext_l1_v3_smoke_offline_rehydrate.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.fulltext_l1_v3_smoke_offline_rehydrate --help`，exit 0；业务未执行。
- **Execution side effects**：读取既存 provider raw response，离线写恢复产物；不新调模型。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: fulltext_l1_v3_smoke_offline_rehydrate.py [-h] --run-dir RUN_DIR

options:
  -h, --help         show this help message and exit
  --run-dir RUN_DIR
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/fulltext_l1_v3_smoke_offline_rehydrate.py:14
parser.add_argument("--run-dir", type=Path, required=True)
```

### `fulltext_offline_reproject`

- **Command**：`python -m code_engine.cli.fulltext_offline_reproject`
- **Purpose**：从 reentry run 离线生成 Evidence Projection。
- **Required arguments**：`parser.add_argument("source_runs", nargs="+", help="Existing immutable fulltext reentry runs")`
- **Optional arguments**：`parser.add_argument("--output-root", default=None)`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`FULLTEXT_L1_V2_MAX_TOKENS`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/fulltext_offline_reproject.py](../src/code_engine/cli/fulltext_offline_reproject.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.fulltext_offline_reproject --help`，exit 0；业务未执行。
- **Execution side effects**：新建 content-addressed projection，零 provider/网络；不 activation。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: fulltext_offline_reproject.py [-h] [--output-root OUTPUT_ROOT]
                                     source_runs [source_runs ...]

CLI for zero-network fulltext evidence reprojection.

positional arguments:
  source_runs           Existing immutable fulltext reentry runs

options:
  -h, --help            show this help message and exit
  --output-root OUTPUT_ROOT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/fulltext_offline_reproject.py:12
parser.add_argument("source_runs", nargs="+", help="Existing immutable fulltext reentry runs")
# src/code_engine/cli/fulltext_offline_reproject.py:13
parser.add_argument("--output-root", default=None)
```

### `fulltext_projection_handoff_replay`

- **Command**：`python -m code_engine.cli.fulltext_projection_handoff_replay`
- **Purpose**：projection-authoritative handoff 与非激活 staging。
- **Required arguments**：`parser.add_argument("--fulltext-run", type=Path, required=True)`；`parser.add_argument("--reentry-run", type=Path, required=True)`；`parser.add_argument("--projection-run", type=Path, required=True)`
- **Optional arguments**：`parser.add_argument("--base-abstract-run", type=Path)`；`parser.add_argument("--output-root", type=Path)`；`parser.add_argument("--staging-only", action="store_true", help="Required safety declaration; activation is never implemented here.")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`FULLTEXT_L1_V2_MAX_TOKENS`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/fulltext_projection_handoff_replay.py](../src/code_engine/cli/fulltext_projection_handoff_replay.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.fulltext_projection_handoff_replay --help`，exit 0；业务未执行。
- **Execution side effects**：创建 handoff/staging/manifest；--staging-only 必需；不 activation，不写正式 DB。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: fulltext_projection_handoff_replay.py [-h] --fulltext-run FULLTEXT_RUN
                                             --reentry-run REENTRY_RUN
                                             --projection-run PROJECTION_RUN
                                             [--base-abstract-run BASE_ABSTRACT_RUN]
                                             [--output-root OUTPUT_ROOT]
                                             [--staging-only]

Build a projection-authoritative handoff and non-activating Atlas staging.

options:
  -h, --help            show this help message and exit
  --fulltext-run FULLTEXT_RUN
  --reentry-run REENTRY_RUN
  --projection-run PROJECTION_RUN
  --base-abstract-run BASE_ABSTRACT_RUN
  --output-root OUTPUT_ROOT
  --staging-only        Required safety declaration; activation is never
                        implemented here.
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/fulltext_projection_handoff_replay.py:13
parser.add_argument("--fulltext-run", type=Path, required=True)
# src/code_engine/cli/fulltext_projection_handoff_replay.py:14
parser.add_argument("--reentry-run", type=Path, required=True)
# src/code_engine/cli/fulltext_projection_handoff_replay.py:15
parser.add_argument("--projection-run", type=Path, required=True)
# src/code_engine/cli/fulltext_projection_handoff_replay.py:16
parser.add_argument("--base-abstract-run", type=Path)
# src/code_engine/cli/fulltext_projection_handoff_replay.py:17
parser.add_argument("--output-root", type=Path)
# src/code_engine/cli/fulltext_projection_handoff_replay.py:18
parser.add_argument("--staging-only", action="store_true", help="Required safety declaration; activation is never implemented here.")
```

### `fulltext_reentry_replay`

- **Command**：`python -m code_engine.cli.fulltext_reentry_replay`
- **Purpose**：消费全文 claims 重跑下游并自动生成 projection。
- **Required arguments**：`parser.add_argument("--case-id", required=True)`；`parser.add_argument("--base-run", type=Path, required=True)`；`parser.add_argument("--fulltext-run", type=Path, required=True)`；`parser.add_argument("--output-suffix", required=True)`
- **Optional arguments**：`parser.add_argument("--output-root", type=Path, default=Path("runs"))`；`parser.add_argument("--output-run", type=Path)`；`parser.add_argument("--network", action="store_true")`；`parser.add_argument("--api", action="store_true")`；`parser.add_argument("--entity-network-lookup", action="store_true")`；`parser.add_argument("--entity-llm-cleaner", action="store_true")`；`parser.add_argument("--overwrite", action="store_true")`；`parser.add_argument("--publish-atlas-handoff", action="store_true", help="Explicitly publish a validated handoff; default is no publication or activation.")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`FULLTEXT_L1_V2_MAX_TOKENS`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/fulltext_reentry_replay.py](../src/code_engine/cli/fulltext_reentry_replay.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.fulltext_reentry_replay --help`，exit 0；业务未执行。
- **Execution side effects**：复制 run、写 downstream artifacts，自动生成新 projection；可选 entity-network/cleaner 联网付费，可选 handoff；overwrite 可删目标。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: fulltext_reentry_replay.py [-h] --case-id CASE_ID --base-run BASE_RUN
                                  --fulltext-run FULLTEXT_RUN
                                  [--output-root OUTPUT_ROOT]
                                  [--output-run OUTPUT_RUN] --output-suffix
                                  OUTPUT_SUFFIX [--network] [--api]
                                  [--entity-network-lookup]
                                  [--entity-llm-cleaner] [--overwrite]
                                  [--publish-atlas-handoff]

Replay downstream evidence stages from existing fulltext L1 claims.

options:
  -h, --help            show this help message and exit
  --case-id CASE_ID
  --base-run BASE_RUN
  --fulltext-run FULLTEXT_RUN
  --output-root OUTPUT_ROOT
  --output-run OUTPUT_RUN
  --output-suffix OUTPUT_SUFFIX
  --network
  --api
  --entity-network-lookup
  --entity-llm-cleaner
  --overwrite
  --publish-atlas-handoff
                        Explicitly publish a validated handoff; default is no
                        publication or activation.
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/fulltext_reentry_replay.py:151
parser.add_argument("--case-id", required=True)
# src/code_engine/cli/fulltext_reentry_replay.py:152
parser.add_argument("--base-run", type=Path, required=True)
# src/code_engine/cli/fulltext_reentry_replay.py:153
parser.add_argument("--fulltext-run", type=Path, required=True)
# src/code_engine/cli/fulltext_reentry_replay.py:154
parser.add_argument("--output-root", type=Path, default=Path("runs"))
# src/code_engine/cli/fulltext_reentry_replay.py:155
parser.add_argument("--output-run", type=Path)
# src/code_engine/cli/fulltext_reentry_replay.py:156
parser.add_argument("--output-suffix", required=True)
# src/code_engine/cli/fulltext_reentry_replay.py:157
parser.add_argument("--network", action="store_true")
# src/code_engine/cli/fulltext_reentry_replay.py:158
parser.add_argument("--api", action="store_true")
# src/code_engine/cli/fulltext_reentry_replay.py:159
parser.add_argument("--entity-network-lookup", action="store_true")
# src/code_engine/cli/fulltext_reentry_replay.py:160
parser.add_argument("--entity-llm-cleaner", action="store_true")
# src/code_engine/cli/fulltext_reentry_replay.py:161
parser.add_argument("--overwrite", action="store_true")
# src/code_engine/cli/fulltext_reentry_replay.py:162
parser.add_argument("--publish-atlas-handoff", action="store_true", help="Explicitly publish a validated handoff; default is no publication or activation.")
```

### `generalization_audit`

- **Command**：`python -m code_engine.cli.generalization_audit`
- **Purpose**：跨 case 泛化与配置审计。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`parser.add_argument("--source-root", default="src")`；`parser.add_argument("--config-root", default="configs")`；`parser.add_argument("--test-root", default="tests")`；`parser.add_argument("--output-root", default="audit_reports")`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/generalization_audit.py](../src/code_engine/cli/generalization_audit.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.generalization_audit --help`，exit 0；业务未执行。
- **Execution side effects**：读取输入，生成检查/审计/汇总报告；不等于正式科学执行。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: generalization_audit.py [-h] [--source-root SOURCE_ROOT]
                               [--config-root CONFIG_ROOT]
                               [--test-root TEST_ROOT]
                               [--output-root OUTPUT_ROOT]

options:
  -h, --help            show this help message and exit
  --source-root SOURCE_ROOT
  --config-root CONFIG_ROOT
  --test-root TEST_ROOT
  --output-root OUTPUT_ROOT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/generalization_audit.py:74
parser.add_argument("--source-root", default="src")
# src/code_engine/cli/generalization_audit.py:75
parser.add_argument("--config-root", default="configs")
# src/code_engine/cli/generalization_audit.py:76
parser.add_argument("--test-root", default="tests")
# src/code_engine/cli/generalization_audit.py:77
parser.add_argument("--output-root", default="audit_reports")
```

### `ingest`

- **Command**：`python -m code_engine.cli.ingest`
- **Purpose**：检索/获取入口，不执行完整 case。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`parser.add_argument("--query")`；`parser.add_argument("--mode", default="intake")`；`parser.add_argument("--search-plan")`；`parser.add_argument("--execute", action="store_true")`；`parser.add_argument("--dry-run", action="store_true")`；`parser.add_argument("--network", action="store_true")`；`parser.add_argument("--no-network", action="store_true")`；`parser.add_argument("--max-papers", type=int, default=50)`；`parser.add_argument("--source", choices=("pmc", "pubmed", "both"), default="both")`；`parser.add_argument("--year-from", type=int)`；`parser.add_argument("--year-to", type=int)`；`parser.add_argument("--repository-root", default=".")`
- **Relevant environment variables**：`NCBI_TOOL`、`NCBI_EMAIL`、`NCBI_API_KEY`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/ingest.py](../src/code_engine/cli/ingest.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.ingest --help`，exit 0；业务未执行。
- **Execution side effects**：按模式生成计划/获取/抽取/报告/cache；execute/api/network/legacy 许可可联网付费；不是通用无副作用查询。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: ingest.py [-h] [--query QUERY] [--mode MODE]
                 [--search-plan SEARCH_PLAN] [--execute] [--dry-run]
                 [--network] [--no-network] [--max-papers MAX_PAPERS]
                 [--source {pmc,pubmed,both}] [--year-from YEAR_FROM]
                 [--year-to YEAR_TO] [--repository-root REPOSITORY_ROOT]

Plan or execute dynamic PMC/PubMed acquisition.

options:
  -h, --help            show this help message and exit
  --query QUERY
  --mode MODE
  --search-plan SEARCH_PLAN
  --execute
  --dry-run
  --network
  --no-network
  --max-papers MAX_PAPERS
  --source {pmc,pubmed,both}
  --year-from YEAR_FROM
  --year-to YEAR_TO
  --repository-root REPOSITORY_ROOT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/ingest.py:17
parser.add_argument("--query")
# src/code_engine/cli/ingest.py:18
parser.add_argument("--mode", default="intake")
# src/code_engine/cli/ingest.py:19
parser.add_argument("--search-plan")
# src/code_engine/cli/ingest.py:20
parser.add_argument("--execute", action="store_true")
# src/code_engine/cli/ingest.py:21
parser.add_argument("--dry-run", action="store_true")
# src/code_engine/cli/ingest.py:22
parser.add_argument("--network", action="store_true")
# src/code_engine/cli/ingest.py:23
parser.add_argument("--no-network", action="store_true")
# src/code_engine/cli/ingest.py:24
parser.add_argument("--max-papers", type=int, default=50)
# src/code_engine/cli/ingest.py:25
parser.add_argument("--source", choices=("pmc", "pubmed", "both"), default="both")
# src/code_engine/cli/ingest.py:26
parser.add_argument("--year-from", type=int)
# src/code_engine/cli/ingest.py:27
parser.add_argument("--year-to", type=int)
# src/code_engine/cli/ingest.py:28
parser.add_argument("--repository-root", default=".")
```

### `intake`

- **Command**：`python -m code_engine.cli.intake`
- **Purpose**：自然语言 intake、search、acquisition 和 L1，未接通后续全链。
- **Required arguments**：`parser.add_argument("--query", required=True)`
- **Optional arguments**：`parser.add_argument("--execute", action="store_true")`；`parser.add_argument("--dry-run", action="store_true")`；`parser.add_argument("--api", action="store_true")`；`parser.add_argument("--no-api", action="store_true")`；`parser.add_argument("--network", action="store_true")`；`parser.add_argument("--no-network", action="store_true")`；`parser.add_argument("--max-papers", type=int, default=30)`；`parser.add_argument("--repository-root", default=".")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`NCBI_TOOL`、`NCBI_EMAIL`、`NCBI_API_KEY`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/intake.py](../src/code_engine/cli/intake.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.intake --help`，exit 0；业务未执行。
- **Execution side effects**：按模式生成计划/获取/抽取/报告/cache；execute/api/network/legacy 许可可联网付费；不是通用无副作用查询。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: intake.py [-h] --query QUERY [--execute] [--dry-run] [--api] [--no-api]
                 [--network] [--no-network] [--max-papers MAX_PAPERS]
                 [--repository-root REPOSITORY_ROOT]

Run guarded natural-language literature intake. For modern run_case-compatible
packages, use code_engine.cli.case_factory.

options:
  -h, --help            show this help message and exit
  --query QUERY
  --execute
  --dry-run
  --api
  --no-api
  --network
  --no-network
  --max-papers MAX_PAPERS
  --repository-root REPOSITORY_ROOT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/intake.py:107
parser.add_argument("--query", required=True)
# src/code_engine/cli/intake.py:108
parser.add_argument("--execute", action="store_true")
# src/code_engine/cli/intake.py:109
parser.add_argument("--dry-run", action="store_true")
# src/code_engine/cli/intake.py:110
parser.add_argument("--api", action="store_true")
# src/code_engine/cli/intake.py:111
parser.add_argument("--no-api", action="store_true")
# src/code_engine/cli/intake.py:112
parser.add_argument("--network", action="store_true")
# src/code_engine/cli/intake.py:113
parser.add_argument("--no-network", action="store_true")
# src/code_engine/cli/intake.py:114
parser.add_argument("--max-papers", type=int, default=30)
# src/code_engine/cli/intake.py:115
parser.add_argument("--repository-root", default=".")
```

### `l2_canonicalization_audit`

- **Command**：`python -m code_engine.cli.l2_canonicalization_audit`
- **Purpose**：审计 L2 canonicalization。
- **Required arguments**：`p.add_argument("--run-dir",required=True)`；`p.add_argument("--output-root",required=True)`
- **Optional arguments**：无独立可确认选项或由委托入口处理。
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/l2_canonicalization_audit.py](../src/code_engine/cli/l2_canonicalization_audit.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.l2_canonicalization_audit --help`，exit 0；业务未执行。
- **Execution side effects**：读取输入，生成检查/审计/汇总报告；不等于正式科学执行。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: l2_canonicalization_audit.py [-h] --run-dir RUN_DIR --output-root
                                    OUTPUT_ROOT

options:
  -h, --help            show this help message and exit
  --run-dir RUN_DIR
  --output-root OUTPUT_ROOT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/l2_canonicalization_audit.py:30
p.add_argument("--run-dir",required=True)
# src/code_engine/cli/l2_canonicalization_audit.py:30
p.add_argument("--output-root",required=True)
```

### `normalize`

- **Command**：`python -m code_engine.cli.normalize`
- **Purpose**：单实体归一化，按许可联网。
- **Required arguments**：`parser.add_argument("--term", required=True)`
- **Optional arguments**：`parser.add_argument("--expected-entity-type", help="Optional type hint for provider routing, e.g. biological_process or disease.")`；`parser.add_argument("--allow-fallback", action="store_true")`；`parser.add_argument("--show-candidates", action="store_true")`；`parser.add_argument("--json", action="store_true", help="Emit JSON; JSON is also the default machine-readable output.")`；`parser.add_argument("--registry-path", help="Explicit curated anchor source; pilot fixtures are never loaded implicitly.")`；`parser.add_argument("--execute", action="store_true")`；`parser.add_argument("--api", action="store_true")`；`parser.add_argument("--network", action="store_true")`；`parser.add_argument("--entity-network-lookup", action="store_true")`；`parser.add_argument("--entity-llm-proposer", action="store_true")`；`parser.add_argument("--entity-resolution-policy")`；`parser.add_argument("--run-dir")`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/normalize.py](../src/code_engine/cli/normalize.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.normalize --help`，exit 0；业务未执行。
- **Execution side effects**：单词归一化；允许联网时调用实体数据源，可能缓存。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: normalize.py [-h] --term TERM
                    [--expected-entity-type EXPECTED_ENTITY_TYPE]
                    [--allow-fallback] [--show-candidates] [--json]
                    [--registry-path REGISTRY_PATH] [--execute] [--api]
                    [--network] [--entity-network-lookup]
                    [--entity-llm-proposer]
                    [--entity-resolution-policy ENTITY_RESOLUTION_POLICY]
                    [--run-dir RUN_DIR]

Resolve one term through the auditable EntityResolutionHub.

options:
  -h, --help            show this help message and exit
  --term TERM
  --expected-entity-type EXPECTED_ENTITY_TYPE
                        Optional type hint for provider routing, e.g.
                        biological_process or disease.
  --allow-fallback
  --show-candidates
  --json                Emit JSON; JSON is also the default machine-readable
                        output.
  --registry-path REGISTRY_PATH
                        Explicit curated anchor source; pilot fixtures are
                        never loaded implicitly.
  --execute
  --api
  --network
  --entity-network-lookup
  --entity-llm-proposer
  --entity-resolution-policy ENTITY_RESOLUTION_POLICY
  --run-dir RUN_DIR
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/normalize.py:16
parser.add_argument("--term", required=True)
# src/code_engine/cli/normalize.py:17
parser.add_argument("--expected-entity-type", help="Optional type hint for provider routing, e.g. biological_process or disease.")
# src/code_engine/cli/normalize.py:18
parser.add_argument("--allow-fallback", action="store_true")
# src/code_engine/cli/normalize.py:19
parser.add_argument("--show-candidates", action="store_true")
# src/code_engine/cli/normalize.py:20
parser.add_argument("--json", action="store_true", help="Emit JSON; JSON is also the default machine-readable output.")
# src/code_engine/cli/normalize.py:21
parser.add_argument("--registry-path", help="Explicit curated anchor source; pilot fixtures are never loaded implicitly.")
# src/code_engine/cli/normalize.py:22
parser.add_argument("--execute", action="store_true")
# src/code_engine/cli/normalize.py:23
parser.add_argument("--api", action="store_true")
# src/code_engine/cli/normalize.py:24
parser.add_argument("--network", action="store_true")
# src/code_engine/cli/normalize.py:25
parser.add_argument("--entity-network-lookup", action="store_true")
# src/code_engine/cli/normalize.py:26
parser.add_argument("--entity-llm-proposer", action="store_true")
# src/code_engine/cli/normalize.py:27
parser.add_argument("--entity-resolution-policy")
# src/code_engine/cli/normalize.py:28
parser.add_argument("--run-dir")
```

### `print_env_template`

- **Command**：`python -m code_engine.cli.print_env_template`
- **Purpose**：打印 provider 环境变量模板，不打印真实 secret。
- **Required arguments**：`p.add_argument("--provider",choices=("deepseek",),required=True)`
- **Optional arguments**：`p.add_argument("--model")`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/print_env_template.py](../src/code_engine/cli/print_env_template.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.print_env_template --help`，exit 0；业务未执行。
- **Execution side effects**：stdout 打印空密钥模板；不修改配置。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: print_env_template.py [-h] --provider {deepseek} [--model MODEL]

options:
  -h, --help            show this help message and exit
  --provider {deepseek}
  --model MODEL
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/print_env_template.py:4
p.add_argument("--provider",choices=("deepseek",),required=True)
# src/code_engine/cli/print_env_template.py:4
p.add_argument("--model")
```

### `query`

- **Command**：`python -m code_engine.cli.query`
- **Purpose**：解析/覆盖/计划/问答/intake 等多模式查询。
- **Required arguments**：`parser.add_argument("--query", required=True)`
- **Optional arguments**：`parser.add_argument("--mode", choices=("parse", "coverage", "plan", "answer", "intent", "search-plan", "l1-plan", "intake", "update"), default="answer")`；`parser.add_argument("--dry-run", action="store_true", help="Retained explicitly for update planning.")`；`parser.add_argument("--no-api", action="store_true", help="Explicitly document offline execution.")`；`parser.add_argument("--max-new-papers", type=int)`；`parser.add_argument("--max-api-calls", type=int)`；`parser.add_argument("--max-chunks", type=int)`；`parser.add_argument("--max-tokens", type=int)`；`parser.add_argument("--candidate-papers", help="Optional fixture/mock candidate-paper JSON list; no search is executed.")`；`parser.add_argument("--repository-root", default=".")`；`parser.add_argument(         "--legacy-source",         help="Explicit archived repository root; never selected automatically.",     )`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/query.py](../src/code_engine/cli/query.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.query --help`，exit 0；业务未执行。
- **Execution side effects**：按模式生成计划/获取/抽取/报告/cache；execute/api/network/legacy 许可可联网付费；不是通用无副作用查询。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: query.py [-h] --query QUERY
                [--mode {parse,coverage,plan,answer,intent,search-plan,l1-plan,intake,update}]
                [--dry-run] [--no-api] [--max-new-papers MAX_NEW_PAPERS]
                [--max-api-calls MAX_API_CALLS] [--max-chunks MAX_CHUNKS]
                [--max-tokens MAX_TOKENS]
                [--candidate-papers CANDIDATE_PAPERS]
                [--repository-root REPOSITORY_ROOT]
                [--legacy-source LEGACY_SOURCE]

Query local C.O.D.E. artifacts without implicit API calls.

options:
  -h, --help            show this help message and exit
  --query QUERY
  --mode {parse,coverage,plan,answer,intent,search-plan,l1-plan,intake,update}
  --dry-run             Retained explicitly for update planning.
  --no-api              Explicitly document offline execution.
  --max-new-papers MAX_NEW_PAPERS
  --max-api-calls MAX_API_CALLS
  --max-chunks MAX_CHUNKS
  --max-tokens MAX_TOKENS
  --candidate-papers CANDIDATE_PAPERS
                        Optional fixture/mock candidate-paper JSON list; no
                        search is executed.
  --repository-root REPOSITORY_ROOT
  --legacy-source LEGACY_SOURCE
                        Explicit archived repository root; never selected
                        automatically.
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/query.py:24
parser.add_argument("--query", required=True)
# src/code_engine/cli/query.py:25
parser.add_argument("--mode", choices=("parse", "coverage", "plan", "answer", "intent", "search-plan", "l1-plan", "intake", "update"), default="answer")
# src/code_engine/cli/query.py:26
parser.add_argument("--dry-run", action="store_true", help="Retained explicitly for update planning.")
# src/code_engine/cli/query.py:27
parser.add_argument("--no-api", action="store_true", help="Explicitly document offline execution.")
# src/code_engine/cli/query.py:28
parser.add_argument("--max-new-papers", type=int)
# src/code_engine/cli/query.py:29
parser.add_argument("--max-api-calls", type=int)
# src/code_engine/cli/query.py:30
parser.add_argument("--max-chunks", type=int)
# src/code_engine/cli/query.py:31
parser.add_argument("--max-tokens", type=int)
# src/code_engine/cli/query.py:32
parser.add_argument("--candidate-papers", help="Optional fixture/mock candidate-paper JSON list; no search is executed.")
# src/code_engine/cli/query.py:33
parser.add_argument("--repository-root", default=".")
# src/code_engine/cli/query.py:34
parser.add_argument(
        "--legacy-source",
        help="Explicit archived repository root; never selected automatically.",
    )
```

### `repair_fulltext_candidate_pmcids`

- **Command**：`python -m code_engine.cli.repair_fulltext_candidate_pmcids`
- **Purpose**：已有候选的权威 PMCID 修复。
- **Required arguments**：`parser.add_argument("--source-run", required=True, type=Path)`
- **Optional arguments**：`output.add_argument("--output-run", type=Path)`；`output.add_argument("--output-root", type=Path)`；`parser.add_argument("--output-suffix")`；`parser.add_argument("--network", action="store_true")`；`parser.add_argument("--refresh-cache", action="store_true")`；`parser.add_argument("--verify-reverse", action=argparse.BooleanOptionalAction, default=True)`；`parser.add_argument("--overwrite", action="store_true")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`NCBI_TOOL`、`NCBI_EMAIL`、`NCBI_API_KEY`、`FULLTEXT_L1_V2_MAX_TOKENS`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/repair_fulltext_candidate_pmcids.py](../src/code_engine/cli/repair_fulltext_candidate_pmcids.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.repair_fulltext_candidate_pmcids --help`，exit 0；业务未执行。
- **Execution side effects**：创建修复 run 和审计缓存；--network/refresh-cache 可联网，overwrite 可删目标。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: repair_fulltext_candidate_pmcids.py [-h] --source-run SOURCE_RUN
                                           [--output-run OUTPUT_RUN | --output-root OUTPUT_ROOT]
                                           [--output-suffix OUTPUT_SUFFIX]
                                           [--network] [--refresh-cache]
                                           [--verify-reverse | --no-verify-reverse]
                                           [--overwrite]

Authoritatively re-resolve candidate PMCIDs from PMID keys.

options:
  -h, --help            show this help message and exit
  --source-run SOURCE_RUN
  --output-run OUTPUT_RUN
  --output-root OUTPUT_ROOT
  --output-suffix OUTPUT_SUFFIX
  --network
  --refresh-cache
  --verify-reverse, --no-verify-reverse
  --overwrite
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/repair_fulltext_candidate_pmcids.py:182
parser.add_argument("--source-run", required=True, type=Path)
# src/code_engine/cli/repair_fulltext_candidate_pmcids.py:183
output.add_argument("--output-run", type=Path)
# src/code_engine/cli/repair_fulltext_candidate_pmcids.py:183
output.add_argument("--output-root", type=Path)
# src/code_engine/cli/repair_fulltext_candidate_pmcids.py:184
parser.add_argument("--output-suffix")
# src/code_engine/cli/repair_fulltext_candidate_pmcids.py:184
parser.add_argument("--network", action="store_true")
# src/code_engine/cli/repair_fulltext_candidate_pmcids.py:185
parser.add_argument("--refresh-cache", action="store_true")
# src/code_engine/cli/repair_fulltext_candidate_pmcids.py:186
parser.add_argument("--verify-reverse", action=argparse.BooleanOptionalAction, default=True)
# src/code_engine/cli/repair_fulltext_candidate_pmcids.py:187
parser.add_argument("--overwrite", action="store_true")
```

### `replay_case_from_stage`

- **Command**：`python -m code_engine.cli.replay_case_from_stage`
- **Purpose**：由既有 run 指定阶段重放并导出。
- **Required arguments**：`p.add_argument("--case-profile",required=True)`；`p.add_argument("--search-plan-file",required=True)`；`p.add_argument("--source-run",required=True)`；`p.add_argument("--from-stage",choices=("l2","l3","l6","bundle"),required=True)`；`p.add_argument("--output-suffix",required=True)`；`p.add_argument("--bundle-id-suffix",required=True)`
- **Optional arguments**：`p.add_argument("--output-root",default="runs")`；`p.add_argument("--no-l1",action="store_true")`；`p.add_argument("--network",action="store_true",help="Enable external entity database lookups (PubChem, ChEMBL, MyGene, UniProt) during entity normalization.")`；`p.add_argument("--no-network",action="store_true",help="Explicitly disable external entity lookups (default behavior).")`；`p.add_argument("--api",action="store_true",help="Enable API-based services alongside network lookups.")`；`p.add_argument("--entity-network-lookup",action="store_true",help="Enable external entity database candidate generation (PubChem, ChEMBL, MyGene, UniProt). Requires --network.")`；`p.add_argument("--no-entity-network-lookup",action="store_true",help="Explicitly disable external entity database lookups (default).")`；`p.add_argument("--entity-llm-cleaner",action="store_true",help="Enable LLM-assisted entity surface cleaning before external lookup.")`；`p.add_argument("--no-entity-llm-cleaner",action="store_true",help="Explicitly disable LLM entity surface cleaner (default).")`；`p.add_argument("--skip-fulltext",action="store_true")`；`p.add_argument("--skip-l7",action="store_true")`；`p.add_argument("--overwrite-bundle",action="store_true")`；`p.add_argument("--atlas-output-root",default="system_b_outputs/system_a_sync")`；`p.add_argument("--atlas-database-url")`；`p.add_argument("--no-atlas-publish",action="store_true")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`。本模块直接读取：L1_PROVIDER、MODEL_NAME。
- **Source file**：[src/code_engine/cli/replay_case_from_stage.py](../src/code_engine/cli/replay_case_from_stage.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.replay_case_from_stage --help`，exit 0；业务未执行。
- **Execution side effects**：读取既存产物重放/投影并写新产物；按实体/API/overwrite/publish 参数可能联网、覆盖或交付。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: replay_case_from_stage.py [-h] --case-profile CASE_PROFILE
                                 --search-plan-file SEARCH_PLAN_FILE
                                 --source-run SOURCE_RUN --from-stage
                                 {l2,l3,l6,bundle} [--output-root OUTPUT_ROOT]
                                 --output-suffix OUTPUT_SUFFIX
                                 --bundle-id-suffix BUNDLE_ID_SUFFIX [--no-l1]
                                 [--network] [--no-network] [--api]
                                 [--entity-network-lookup]
                                 [--no-entity-network-lookup]
                                 [--entity-llm-cleaner]
                                 [--no-entity-llm-cleaner] [--skip-fulltext]
                                 [--skip-l7] [--overwrite-bundle]
                                 [--atlas-output-root ATLAS_OUTPUT_ROOT]
                                 [--atlas-database-url ATLAS_DATABASE_URL]
                                 [--no-atlas-publish]

options:
  -h, --help            show this help message and exit
  --case-profile CASE_PROFILE
  --search-plan-file SEARCH_PLAN_FILE
  --source-run SOURCE_RUN
  --from-stage {l2,l3,l6,bundle}
  --output-root OUTPUT_ROOT
  --output-suffix OUTPUT_SUFFIX
  --bundle-id-suffix BUNDLE_ID_SUFFIX
  --no-l1
  --network             Enable external entity database lookups (PubChem,
                        ChEMBL, MyGene, UniProt) during entity normalization.
  --no-network          Explicitly disable external entity lookups (default
                        behavior).
  --api                 Enable API-based services alongside network lookups.
  --entity-network-lookup
                        Enable external entity database candidate generation
                        (PubChem, ChEMBL, MyGene, UniProt). Requires
                        --network.
  --no-entity-network-lookup
                        Explicitly disable external entity database lookups
                        (default).
  --entity-llm-cleaner  Enable LLM-assisted entity surface cleaning before
                        external lookup.
  --no-entity-llm-cleaner
                        Explicitly disable LLM entity surface cleaner
                        (default).
  --skip-fulltext
  --skip-l7
  --overwrite-bundle
  --atlas-output-root ATLAS_OUTPUT_ROOT
  --atlas-database-url ATLAS_DATABASE_URL
  --no-atlas-publish
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--case-profile",required=True)
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--search-plan-file",required=True)
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--source-run",required=True)
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--from-stage",choices=("l2","l3","l6","bundle"),required=True)
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--output-root",default="runs")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--output-suffix",required=True)
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--bundle-id-suffix",required=True)
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--no-l1",action="store_true")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--network",action="store_true",help="Enable external entity database lookups (PubChem, ChEMBL, MyGene, UniProt) during entity normalization.")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--no-network",action="store_true",help="Explicitly disable external entity lookups (default behavior).")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--api",action="store_true",help="Enable API-based services alongside network lookups.")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--entity-network-lookup",action="store_true",help="Enable external entity database candidate generation (PubChem, ChEMBL, MyGene, UniProt). Requires --network.")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--no-entity-network-lookup",action="store_true",help="Explicitly disable external entity database lookups (default).")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--entity-llm-cleaner",action="store_true",help="Enable LLM-assisted entity surface cleaning before external lookup.")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--no-entity-llm-cleaner",action="store_true",help="Explicitly disable LLM entity surface cleaner (default).")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--skip-fulltext",action="store_true")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--skip-l7",action="store_true")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--overwrite-bundle",action="store_true")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--atlas-output-root",default="system_b_outputs/system_a_sync")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--atlas-database-url")
# src/code_engine/cli/replay_case_from_stage.py:526
p.add_argument("--no-atlas-publish",action="store_true")
```

### `replay_case_stages`

- **Command**：`python -m code_engine.cli.replay_case_stages`
- **Purpose**：按既存 case 重放指定科学层。
- **Required arguments**：`p.add_argument("--case-id",required=True)`；`p.add_argument("--case-version",required=True)`；`p.add_argument("--output-bundle",type=Path,required=True)`
- **Optional arguments**：`p.add_argument("--source-run",type=Path)`；`p.add_argument("--source-bundle",type=Path)`；`p.add_argument("--from-stage",choices=("l2","l3","l6","bundle","fulltext_discovery","fulltext_l1","weak_conflict"),default="l2")`；`p.add_argument("--to-stage",choices=("bundle",),default="bundle")`；`p.add_argument("--no-llm",action="store_true")`；`p.add_argument("--no-network",action="store_true")`；`p.add_argument("--api",action="store_true")`；`p.add_argument("--network",action="store_true")`；`p.add_argument("--overwrite-bundle",action="store_true")`；`p.add_argument("--fulltext-max-papers",type=int,default=20)`；`p.add_argument("--fulltext-max-sections-per-paper",type=int,default=12)`；`p.add_argument("--fulltext-max-total-chunks",type=int,default=200)`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`。本模块直接读取：L1_PROVIDER、MODEL_NAME。
- **Source file**：[src/code_engine/cli/replay_case_stages.py](../src/code_engine/cli/replay_case_stages.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.replay_case_stages --help`，exit 0；业务未执行。
- **Execution side effects**：读取既存产物重放/投影并写新产物；按实体/API/overwrite/publish 参数可能联网、覆盖或交付。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: replay_case_stages.py [-h] --case-id CASE_ID [--source-run SOURCE_RUN]
                             [--source-bundle SOURCE_BUNDLE]
                             [--from-stage {l2,l3,l6,bundle,fulltext_discovery,fulltext_l1,weak_conflict}]
                             [--to-stage {bundle}] --case-version CASE_VERSION
                             --output-bundle OUTPUT_BUNDLE [--no-llm]
                             [--no-network] [--api] [--network]
                             [--overwrite-bundle]
                             [--fulltext-max-papers FULLTEXT_MAX_PAPERS]
                             [--fulltext-max-sections-per-paper FULLTEXT_MAX_SECTIONS_PER_PAPER]
                             [--fulltext-max-total-chunks FULLTEXT_MAX_TOTAL_CHUNKS]

Replay downstream stages, including optional online fulltext discovery.

options:
  -h, --help            show this help message and exit
  --case-id CASE_ID
  --source-run SOURCE_RUN
  --source-bundle SOURCE_BUNDLE
  --from-stage {l2,l3,l6,bundle,fulltext_discovery,fulltext_l1,weak_conflict}
  --to-stage {bundle}
  --case-version CASE_VERSION
  --output-bundle OUTPUT_BUNDLE
  --no-llm
  --no-network
  --api
  --network
  --overwrite-bundle
  --fulltext-max-papers FULLTEXT_MAX_PAPERS
  --fulltext-max-sections-per-paper FULLTEXT_MAX_SECTIONS_PER_PAPER
  --fulltext-max-total-chunks FULLTEXT_MAX_TOTAL_CHUNKS
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/replay_case_stages.py:92
p.add_argument("--case-id",required=True)
# src/code_engine/cli/replay_case_stages.py:92
p.add_argument("--source-run",type=Path)
# src/code_engine/cli/replay_case_stages.py:92
p.add_argument("--source-bundle",type=Path)
# src/code_engine/cli/replay_case_stages.py:93
p.add_argument("--from-stage",choices=("l2","l3","l6","bundle","fulltext_discovery","fulltext_l1","weak_conflict"),default="l2")
# src/code_engine/cli/replay_case_stages.py:93
p.add_argument("--to-stage",choices=("bundle",),default="bundle")
# src/code_engine/cli/replay_case_stages.py:94
p.add_argument("--case-version",required=True)
# src/code_engine/cli/replay_case_stages.py:94
p.add_argument("--output-bundle",type=Path,required=True)
# src/code_engine/cli/replay_case_stages.py:95
p.add_argument("--no-llm",action="store_true")
# src/code_engine/cli/replay_case_stages.py:95
p.add_argument("--no-network",action="store_true")
# src/code_engine/cli/replay_case_stages.py:95
p.add_argument("--api",action="store_true")
# src/code_engine/cli/replay_case_stages.py:95
p.add_argument("--network",action="store_true")
# src/code_engine/cli/replay_case_stages.py:95
p.add_argument("--overwrite-bundle",action="store_true")
# src/code_engine/cli/replay_case_stages.py:96
p.add_argument("--fulltext-max-papers",type=int,default=20)
# src/code_engine/cli/replay_case_stages.py:96
p.add_argument("--fulltext-max-sections-per-paper",type=int,default=12)
# src/code_engine/cli/replay_case_stages.py:96
p.add_argument("--fulltext-max-total-chunks",type=int,default=200)
```

### `reproject_intervention_semantics`

- **Command**：`python -m code_engine.cli.reproject_intervention_semantics`
- **Purpose**：对既存 run 重新投影 intervention 语义。
- **Required arguments**：`parser.add_argument("run_dir", type=Path)`
- **Optional arguments**：`parser.add_argument("--reports-dir", type=Path, default=Path("reports"))`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/reproject_intervention_semantics.py](../src/code_engine/cli/reproject_intervention_semantics.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.reproject_intervention_semantics --help`，exit 0；业务未执行。
- **Execution side effects**：读取既存产物重放/投影并写新产物；按实体/API/overwrite/publish 参数可能联网、覆盖或交付。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: reproject_intervention_semantics.py [-h] [--reports-dir REPORTS_DIR]
                                           run_dir

positional arguments:
  run_dir

options:
  -h, --help            show this help message and exit
  --reports-dir REPORTS_DIR
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/reproject_intervention_semantics.py:181
parser.add_argument("run_dir", type=Path)
# src/code_engine/cli/reproject_intervention_semantics.py:182
parser.add_argument("--reports-dir", type=Path, default=Path("reports"))
```

### `review_case002_search_plan`

- **Command**：`python -m code_engine.cli.review_case002_search_plan`
- **Purpose**：特定 case002 检索计划审计，不是通用规划入口。
- **Required arguments**：`p.add_argument('--search-plan-file',required=True)`
- **Optional arguments**：`p.add_argument('--output-root',default='search_plan_reviews')`；`p.add_argument('--network-diagnostics',action='store_true')`；`p.add_argument('--timeout-seconds',type=float,default=20)`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/review_case002_search_plan.py](../src/code_engine/cli/review_case002_search_plan.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.review_case002_search_plan --help`，exit 0；业务未执行。
- **Execution side effects**：读取输入，生成检查/审计/汇总报告；不等于正式科学执行。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: review_case002_search_plan.py [-h] --search-plan-file SEARCH_PLAN_FILE
                                     [--output-root OUTPUT_ROOT]
                                     [--network-diagnostics]
                                     [--timeout-seconds TIMEOUT_SECONDS]

options:
  -h, --help            show this help message and exit
  --search-plan-file SEARCH_PLAN_FILE
  --output-root OUTPUT_ROOT
  --network-diagnostics
  --timeout-seconds TIMEOUT_SECONDS
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/review_case002_search_plan.py:7
p.add_argument('--search-plan-file',required=True)
# src/code_engine/cli/review_case002_search_plan.py:7
p.add_argument('--output-root',default='search_plan_reviews')
# src/code_engine/cli/review_case002_search_plan.py:7
p.add_argument('--network-diagnostics',action='store_true')
# src/code_engine/cli/review_case002_search_plan.py:7
p.add_argument('--timeout-seconds',type=float,default=20)
```

### `run`

- **Command**：`python -m code_engine.cli.run`
- **Purpose**：自然语言 workflow 或既存 run resume/rebuild。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`parser.add_argument("--query")`；`parser.add_argument("--rebuild-from-run", type=Path)`；`parser.add_argument("--rebuild-stages", default="graph,hypothesis,report")`；`parser.add_argument("--output-run-suffix", default="rebuilt_graph_gate")`；`parser.add_argument("--external-data-root", type=Path, default=Path("data/external"))`；`parser.add_argument("--enable-lincs-local-validation", action="store_true")`；`parser.add_argument("--lincs-dataset", default="GSE70138")`；`parser.add_argument("--case-profile", type=Path)`；`parser.add_argument("--enable-fulltext-confirmation", action="store_true")`；`parser.add_argument("--fulltext-max-papers", type=int, default=20)`；`parser.add_argument("--fulltext-max-sections-per-paper", type=int, default=12)`；`parser.add_argument("--fulltext-max-chunks-per-paper", type=int, default=24)`；`parser.add_argument("--fulltext-max-chars-per-chunk", type=int, default=6000)`；`parser.add_argument("--fulltext-max-total-chunks", type=int, default=200)`；`parser.add_argument("--fulltext-l1-read-timeout-seconds", type=float, default=240)`；`parser.add_argument("--fulltext-l1-max-retries", type=int, default=1)`；`parser.add_argument("--fulltext-l1-max-tokens", type=int)`；`parser.add_argument("--fulltext-include-near-conflicts", action="store_true")`；`parser.add_argument("--resume", type=Path)`；`parser.add_argument("--run-dir", type=Path)`；`parser.add_argument("--until", choices=STEP_ORDER, default="report")`；`mode.add_argument("--dry-run", action="store_true")`；`mode.add_argument("--execute", action="store_true")`；`api.add_argument("--api", action="store_true")`；`api.add_argument("--no-api", action="store_true")`；`network.add_argument("--network", action="store_true")`；`network.add_argument("--no-network", action="store_true")`；`parser.add_argument("--max-papers", type=int)`；`parser.add_argument("--diversify-acquisition", action="store_true")`；`parser.add_argument("--per-query-max-results", type=int)`；`parser.add_argument("--per-query-group-max-results", action="append", default=[], metavar="GROUP=N")`；`parser.add_argument("--reserve-query-group", action="append", default=[], metavar="GROUP=N")`；`parser.add_argument("--paper-year-from", type=int)`；`parser.add_argument("--paper-year-to", type=int)`；`parser.add_argument("--temporal-role", choices=("discovery", "validation", "unrestricted"), default="unrestricted")`；`parser.add_argument("--pubmed-date-syntax", choices=("pdat_range", "date_publication_range"), default="pdat_range")`；`parser.add_argument("--save-search-plan", type=Path)`；`parser.add_argument("--search-plan-file", type=Path)`；`parser.add_argument("--freeze-search-plan", action="store_true")`；`parser.add_argument("--replay-search-plan", action="store_true")`；`parser.add_argument("--fail-if-search-plan-drift", action="store_true")`；`parser.add_argument("--allow-legacy", action="store_true")`；`parser.add_argument("--allow-uncertain-intake", action="store_true")`；`parser.add_argument("--allow-deterministic-search-fallback", action="store_true")`；`parser.add_argument("--disable-llm-search-intent", action="store_true")`；`parser.add_argument("--semantic-confidence-threshold", type=float, default=0.6)`；`entity_network.add_argument("--entity-network-lookup", action="store_true")`；`entity_network.add_argument("--no-entity-network-lookup", action="store_true")`；`entity_llm.add_argument("--entity-llm-proposer", action="store_true")`；`entity_llm.add_argument("--no-entity-llm-proposer", action="store_true")`；`entity_cleaner.add_argument("--entity-llm-cleaner", action="store_true")`；`entity_cleaner.add_argument("--no-entity-llm-cleaner", action="store_true")`；`parser.add_argument("--entity-resolution-policy")`；`parser.add_argument("--entity-registry-path", type=Path)`；`parser.add_argument("--pilot-profile", choices=("ketamine",))`；`parser.add_argument(         "--l1-mode",         choices=("abstract_screening", "progressive_fulltext", "fulltext_oracle", "legacy"),         default="abstract_screening",     )`；`fulltext.add_argument("--enable-fulltext-escalation", action="store_true")`；`fulltext.add_argument("--no-fulltext-escalation", action="store_true")`；`parser.add_argument("--fulltext-escalation-trigger", choices=("conflict_entropy",), default="conflict_entropy")`；`parser.add_argument("--min-abstract-conflict-entropy", type=float, default=0.65)`；`parser.add_argument("--min-abstract-evidence-count", type=int, default=3)`；`parser.add_argument("--max-fulltext-papers-per-conflict", type=int, default=5)`；`parser.add_argument("--max-sections-per-paper", type=int, default=5)`；`parser.add_argument("--max-spans-per-paper", type=int, default=8)`；`parser.add_argument("--max-l1-calls-per-prompt", type=int)`；`parser.add_argument("--max-l1-input-tokens-per-prompt", type=int)`；`parser.add_argument("--l1-budget-usd", type=float)`；`parser.add_argument("--l1-pricing-profile", default="deepseek_default")`；`parser.add_argument("--l1-provider", choices=("deepseek",))`；`parser.add_argument("--l1-model")`；`parser.add_argument("--l1-read-timeout-seconds", type=float)`；`parser.add_argument("--l1-connect-timeout-seconds", type=float)`；`parser.add_argument("--l1-max-retries", type=int)`；`parser.add_argument("--allow-budget-overrun", action="store_true")`；`parser.add_argument("--global-corpus-dir", type=Path)`；`registry.add_argument("--enable-paper-registry", action="store_true", default=True)`；`registry.add_argument("--no-paper-registry", action="store_true")`；`corpus_update.add_argument("--update-global-corpus", action="store_true")`；`corpus_update.add_argument("--no-update-global-corpus", action="store_true")`；`parser.add_argument("--allow-title-hash-paper-merge", action="store_true")`；`task_cache.add_argument("--enable-l1-task-cache", action="store_true", default=True)`；`task_cache.add_argument("--no-l1-task-cache", action="store_true")`；`parser.add_argument("--allow-compatible-l1-task-reuse", action="store_true")`；`parser.add_argument("--force-reprocess-l1", action="store_true")`；`parser.add_argument("--force-reprocess-paper", action="append", default=[])`；`paper_cache.add_argument("--enable-paper-artifact-cache", action="store_true", default=True)`；`paper_cache.add_argument("--no-cross-batch-paper-cache", action="store_true")`；`parser.add_argument(         "--paper-artifact-cache-index", type=Path,         default=Path("data/index/paper_artifact_cache/paper_artifact_cache_index.jsonl"),     )`；`parser.add_argument("--build-paper-artifact-cache-from-runs", action="store_true")`；`merge.add_argument("--merge-knowledge-store", action="store_true", default=True)`；`merge.add_argument("--no-merge-knowledge-store", action="store_true")`；`global_merge.add_argument("--update-global-knowledge-store", action="store_true")`；`global_merge.add_argument("--no-update-global-knowledge-store", action="store_true")`；`coverage.add_argument("--coverage-precheck", action="store_true")`；`coverage.add_argument("--no-coverage-precheck", action="store_true")`；`parser.add_argument("--coverage-threshold", type=float, default=0.75)`；`parser.add_argument("--allow-coverage-short-circuit", action="store_true")`；`timeline.add_argument("--enable-conflict-timeline", action="store_true", default=True)`；`timeline.add_argument("--no-conflict-timeline", action="store_true")`；`parser.add_argument("--timeline-cutoff-year", type=int)`；`parser.add_argument("--timeline-window-size", type=int, default=5)`；`parser.add_argument("--timeline-min-conflict-papers", type=int, default=3)`；`parser.add_argument("--timeline-min-later-papers", type=int, default=1)`；`evidence_graph.add_argument("--enable-evidence-graph", action="store_true", default=True)`；`evidence_graph.add_argument("--no-evidence-graph", action="store_true")`；`parser.add_argument("--evidence-graph-min-conflict-papers", type=int, default=2)`；`parser.add_argument("--evidence-graph-conflict-entropy-threshold", type=float, default=0.55)`；`parser.add_argument("--evidence-graph-max-edges", type=int)`；`external_validation.add_argument("--external-validation", action="store_true")`；`external_validation.add_argument("--no-external-validation", action="store_true")`；`parser.add_argument("--validation-query-mode", choices=("auto", "local_index", "remote_api", "cache_only", "disabled"), default="auto")`；`parser.add_argument("--validation-index-dir")`；`parser.add_argument("--validation-cache-dir")`；`parser.add_argument("--validation-cache-only", action="store_true")`；`parser.add_argument("--validation-disable-cache", action="store_true")`；`parser.add_argument("--validation-validator", action="append", dest="validation_validators")`；`parser.add_argument("--max-validation-validators-per-question", type=int, default=4)`；`parser.add_argument("--validation-max-memory-mb", type=int, default=4096)`；`parser.add_argument("--validation-max-records-per-validator", type=int, default=100)`；`parser.add_argument("--validation-max-records-per-anchor", type=int, default=200)`；`parser.add_argument("--validation-max-signals-per-validator", type=int, default=30)`；`parser.add_argument("--validation-max-signals-per-run", type=int, default=200)`；`parser.add_argument("--validation-max-query-seconds", type=int, default=30)`；`parser.add_argument("--validation-max-raw-payload-bytes", type=int, default=5_000_000)`；`parser.add_argument("--validation-allow-large-local-scan", action="store_true")`；`parser.add_argument("--json", action="store_true", dest="json_output")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`NCBI_TOOL`、`NCBI_EMAIL`、`NCBI_API_KEY`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/run.py](../src/code_engine/cli/run.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.run --help`，exit 0；业务未执行。
- **Execution side effects**：写 run/state/artifacts/reports/cache/bundle；execute/api/network 可检索、下载及付费；部分路径可触发发布，不能将 dry-run 当无文件写入。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: run.py [-h] [--query QUERY] [--rebuild-from-run REBUILD_FROM_RUN]
              [--rebuild-stages REBUILD_STAGES]
              [--output-run-suffix OUTPUT_RUN_SUFFIX]
              [--external-data-root EXTERNAL_DATA_ROOT]
              [--enable-lincs-local-validation]
              [--lincs-dataset LINCS_DATASET] [--case-profile CASE_PROFILE]
              [--enable-fulltext-confirmation]
              [--fulltext-max-papers FULLTEXT_MAX_PAPERS]
              [--fulltext-max-sections-per-paper FULLTEXT_MAX_SECTIONS_PER_PAPER]
              [--fulltext-max-chunks-per-paper FULLTEXT_MAX_CHUNKS_PER_PAPER]
              [--fulltext-max-chars-per-chunk FULLTEXT_MAX_CHARS_PER_CHUNK]
              [--fulltext-max-total-chunks FULLTEXT_MAX_TOTAL_CHUNKS]
              [--fulltext-l1-read-timeout-seconds FULLTEXT_L1_READ_TIMEOUT_SECONDS]
              [--fulltext-l1-max-retries FULLTEXT_L1_MAX_RETRIES]
              [--fulltext-l1-max-tokens FULLTEXT_L1_MAX_TOKENS]
              [--fulltext-include-near-conflicts] [--resume RESUME]
              [--run-dir RUN_DIR]
              [--until {intake,search,acquisition,payload,abstract_l1,l2_abstract,evidence_graph_core,abstract_conflict_screening,fulltext_escalation,fulltext_availability,fulltext_acquisition,fulltext_l1,l2_fulltext,fulltext_conflict_confirmation,l1,l1_5,l2,mechanism,conflict,hypothesis,conflict_timeline,evidence_graph,validation,report}]
              [--dry-run | --execute] [--api | --no-api]
              [--network | --no-network] [--max-papers MAX_PAPERS]
              [--diversify-acquisition]
              [--per-query-max-results PER_QUERY_MAX_RESULTS]
              [--per-query-group-max-results GROUP=N]
              [--reserve-query-group GROUP=N]
              [--paper-year-from PAPER_YEAR_FROM]
              [--paper-year-to PAPER_YEAR_TO]
              [--temporal-role {discovery,validation,unrestricted}]
              [--pubmed-date-syntax {pdat_range,date_publication_range}]
              [--save-search-plan SAVE_SEARCH_PLAN]
              [--search-plan-file SEARCH_PLAN_FILE] [--freeze-search-plan]
              [--replay-search-plan] [--fail-if-search-plan-drift]
              [--allow-legacy] [--allow-uncertain-intake]
              [--allow-deterministic-search-fallback]
              [--disable-llm-search-intent]
              [--semantic-confidence-threshold SEMANTIC_CONFIDENCE_THRESHOLD]
              [--entity-network-lookup | --no-entity-network-lookup]
              [--entity-llm-proposer | --no-entity-llm-proposer]
              [--entity-llm-cleaner | --no-entity-llm-cleaner]
              [--entity-resolution-policy ENTITY_RESOLUTION_POLICY]
              [--entity-registry-path ENTITY_REGISTRY_PATH]
              [--pilot-profile {ketamine}]
              [--l1-mode {abstract_screening,progressive_fulltext,fulltext_oracle,legacy}]
              [--enable-fulltext-escalation | --no-fulltext-escalation]
              [--fulltext-escalation-trigger {conflict_entropy}]
              [--min-abstract-conflict-entropy MIN_ABSTRACT_CONFLICT_ENTROPY]
              [--min-abstract-evidence-count MIN_ABSTRACT_EVIDENCE_COUNT]
              [--max-fulltext-papers-per-conflict MAX_FULLTEXT_PAPERS_PER_CONFLICT]
              [--max-sections-per-paper MAX_SECTIONS_PER_PAPER]
              [--max-spans-per-paper MAX_SPANS_PER_PAPER]
              [--max-l1-calls-per-prompt MAX_L1_CALLS_PER_PROMPT]
              [--max-l1-input-tokens-per-prompt MAX_L1_INPUT_TOKENS_PER_PROMPT]
              [--l1-budget-usd L1_BUDGET_USD]
              [--l1-pricing-profile L1_PRICING_PROFILE]
              [--l1-provider {deepseek}] [--l1-model L1_MODEL]
              [--l1-read-timeout-seconds L1_READ_TIMEOUT_SECONDS]
              [--l1-connect-timeout-seconds L1_CONNECT_TIMEOUT_SECONDS]
              [--l1-max-retries L1_MAX_RETRIES] [--allow-budget-overrun]
              [--global-corpus-dir GLOBAL_CORPUS_DIR]
              [--enable-paper-registry | --no-paper-registry]
              [--update-global-corpus | --no-update-global-corpus]
              [--allow-title-hash-paper-merge]
              [--enable-l1-task-cache | --no-l1-task-cache]
              [--allow-compatible-l1-task-reuse] [--force-reprocess-l1]
              [--force-reprocess-paper FORCE_REPROCESS_PAPER]
              [--enable-paper-artifact-cache | --no-cross-batch-paper-cache]
              [--paper-artifact-cache-index PAPER_ARTIFACT_CACHE_INDEX]
              [--build-paper-artifact-cache-from-runs]
              [--merge-knowledge-store | --no-merge-knowledge-store]
              [--update-global-knowledge-store | --no-update-global-knowledge-store]
              [--coverage-precheck | --no-coverage-precheck]
              [--coverage-threshold COVERAGE_THRESHOLD]
              [--allow-coverage-short-circuit]
              [--enable-conflict-timeline | --no-conflict-timeline]
              [--timeline-cutoff-year TIMELINE_CUTOFF_YEAR]
              [--timeline-window-size TIMELINE_WINDOW_SIZE]
              [--timeline-min-conflict-papers TIMELINE_MIN_CONFLICT_PAPERS]
              [--timeline-min-later-papers TIMELINE_MIN_LATER_PAPERS]
              [--enable-evidence-graph | --no-evidence-graph]
              [--evidence-graph-min-conflict-papers EVIDENCE_GRAPH_MIN_CONFLICT_PAPERS]
              [--evidence-graph-conflict-entropy-threshold EVIDENCE_GRAPH_CONFLICT_ENTROPY_THRESHOLD]
              [--evidence-graph-max-edges EVIDENCE_GRAPH_MAX_EDGES]
              [--external-validation | --no-external-validation]
              [--validation-query-mode {auto,local_index,remote_api,cache_only,disabled}]
              [--validation-index-dir VALIDATION_INDEX_DIR]
              [--validation-cache-dir VALIDATION_CACHE_DIR]
              [--validation-cache-only] [--validation-disable-cache]
              [--validation-validator VALIDATION_VALIDATORS]
              [--max-validation-validators-per-question MAX_VALIDATION_VALIDATORS_PER_QUESTION]
              [--validation-max-memory-mb VALIDATION_MAX_MEMORY_MB]
              [--validation-max-records-per-validator VALIDATION_MAX_RECORDS_PER_VALIDATOR]
              [--validation-max-records-per-anchor VALIDATION_MAX_RECORDS_PER_ANCHOR]
              [--validation-max-signals-per-validator VALIDATION_MAX_SIGNALS_PER_VALIDATOR]
              [--validation-max-signals-per-run VALIDATION_MAX_SIGNALS_PER_RUN]
              [--validation-max-query-seconds VALIDATION_MAX_QUERY_SECONDS]
              [--validation-max-raw-payload-bytes VALIDATION_MAX_RAW_PAYLOAD_BYTES]
              [--validation-allow-large-local-scan] [--json]

Run the C.O.D.E. research workflow

options:
  -h, --help            show this help message and exit
  --query QUERY
  --rebuild-from-run REBUILD_FROM_RUN
  --rebuild-stages REBUILD_STAGES
  --output-run-suffix OUTPUT_RUN_SUFFIX
  --external-data-root EXTERNAL_DATA_ROOT
  --enable-lincs-local-validation
  --lincs-dataset LINCS_DATASET
  --case-profile CASE_PROFILE
  --enable-fulltext-confirmation
  --fulltext-max-papers FULLTEXT_MAX_PAPERS
  --fulltext-max-sections-per-paper FULLTEXT_MAX_SECTIONS_PER_PAPER
  --fulltext-max-chunks-per-paper FULLTEXT_MAX_CHUNKS_PER_PAPER
  --fulltext-max-chars-per-chunk FULLTEXT_MAX_CHARS_PER_CHUNK
  --fulltext-max-total-chunks FULLTEXT_MAX_TOTAL_CHUNKS
  --fulltext-l1-read-timeout-seconds FULLTEXT_L1_READ_TIMEOUT_SECONDS
  --fulltext-l1-max-retries FULLTEXT_L1_MAX_RETRIES
  --fulltext-l1-max-tokens FULLTEXT_L1_MAX_TOKENS
  --fulltext-include-near-conflicts
  --resume RESUME
  --run-dir RUN_DIR
  --until {intake,search,acquisition,payload,abstract_l1,l2_abstract,evidence_graph_core,abstract_conflict_screening,fulltext_escalation,fulltext_availability,fulltext_acquisition,fulltext_l1,l2_fulltext,fulltext_conflict_confirmation,l1,l1_5,l2,mechanism,conflict,hypothesis,conflict_timeline,evidence_graph,validation,report}
  --dry-run
  --execute
  --api
  --no-api
  --network
  --no-network
  --max-papers MAX_PAPERS
  --diversify-acquisition
  --per-query-max-results PER_QUERY_MAX_RESULTS
  --per-query-group-max-results GROUP=N
  --reserve-query-group GROUP=N
  --paper-year-from PAPER_YEAR_FROM
  --paper-year-to PAPER_YEAR_TO
  --temporal-role {discovery,validation,unrestricted}
  --pubmed-date-syntax {pdat_range,date_publication_range}
  --save-search-plan SAVE_SEARCH_PLAN
  --search-plan-file SEARCH_PLAN_FILE
  --freeze-search-plan
  --replay-search-plan
  --fail-if-search-plan-drift
  --allow-legacy
  --allow-uncertain-intake
  --allow-deterministic-search-fallback
  --disable-llm-search-intent
  --semantic-confidence-threshold SEMANTIC_CONFIDENCE_THRESHOLD
  --entity-network-lookup
  --no-entity-network-lookup
  --entity-llm-proposer
  --no-entity-llm-proposer
  --entity-llm-cleaner
  --no-entity-llm-cleaner
  --entity-resolution-policy ENTITY_RESOLUTION_POLICY
  --entity-registry-path ENTITY_REGISTRY_PATH
  --pilot-profile {ketamine}
  --l1-mode {abstract_screening,progressive_fulltext,fulltext_oracle,legacy}
  --enable-fulltext-escalation
  --no-fulltext-escalation
  --fulltext-escalation-trigger {conflict_entropy}
  --min-abstract-conflict-entropy MIN_ABSTRACT_CONFLICT_ENTROPY
  --min-abstract-evidence-count MIN_ABSTRACT_EVIDENCE_COUNT
  --max-fulltext-papers-per-conflict MAX_FULLTEXT_PAPERS_PER_CONFLICT
  --max-sections-per-paper MAX_SECTIONS_PER_PAPER
  --max-spans-per-paper MAX_SPANS_PER_PAPER
  --max-l1-calls-per-prompt MAX_L1_CALLS_PER_PROMPT
  --max-l1-input-tokens-per-prompt MAX_L1_INPUT_TOKENS_PER_PROMPT
  --l1-budget-usd L1_BUDGET_USD
  --l1-pricing-profile L1_PRICING_PROFILE
  --l1-provider {deepseek}
  --l1-model L1_MODEL
  --l1-read-timeout-seconds L1_READ_TIMEOUT_SECONDS
  --l1-connect-timeout-seconds L1_CONNECT_TIMEOUT_SECONDS
  --l1-max-retries L1_MAX_RETRIES
  --allow-budget-overrun
  --global-corpus-dir GLOBAL_CORPUS_DIR
  --enable-paper-registry
  --no-paper-registry
  --update-global-corpus
  --no-update-global-corpus
  --allow-title-hash-paper-merge
  --enable-l1-task-cache
  --no-l1-task-cache
  --allow-compatible-l1-task-reuse
  --force-reprocess-l1
  --force-reprocess-paper FORCE_REPROCESS_PAPER
  --enable-paper-artifact-cache
  --no-cross-batch-paper-cache
  --paper-artifact-cache-index PAPER_ARTIFACT_CACHE_INDEX
  --build-paper-artifact-cache-from-runs
  --merge-knowledge-store
  --no-merge-knowledge-store
  --update-global-knowledge-store
  --no-update-global-knowledge-store
  --coverage-precheck
  --no-coverage-precheck
  --coverage-threshold COVERAGE_THRESHOLD
  --allow-coverage-short-circuit
  --enable-conflict-timeline
  --no-conflict-timeline
  --timeline-cutoff-year TIMELINE_CUTOFF_YEAR
  --timeline-window-size TIMELINE_WINDOW_SIZE
  --timeline-min-conflict-papers TIMELINE_MIN_CONFLICT_PAPERS
  --timeline-min-later-papers TIMELINE_MIN_LATER_PAPERS
  --enable-evidence-graph
  --no-evidence-graph
  --evidence-graph-min-conflict-papers EVIDENCE_GRAPH_MIN_CONFLICT_PAPERS
  --evidence-graph-conflict-entropy-threshold EVIDENCE_GRAPH_CONFLICT_ENTROPY_THRESHOLD
  --evidence-graph-max-edges EVIDENCE_GRAPH_MAX_EDGES
  --external-validation
  --no-external-validation
  --validation-query-mode {auto,local_index,remote_api,cache_only,disabled}
  --validation-index-dir VALIDATION_INDEX_DIR
  --validation-cache-dir VALIDATION_CACHE_DIR
  --validation-cache-only
  --validation-disable-cache
  --validation-validator VALIDATION_VALIDATORS
  --max-validation-validators-per-question MAX_VALIDATION_VALIDATORS_PER_QUESTION
  --validation-max-memory-mb VALIDATION_MAX_MEMORY_MB
  --validation-max-records-per-validator VALIDATION_MAX_RECORDS_PER_VALIDATOR
  --validation-max-records-per-anchor VALIDATION_MAX_RECORDS_PER_ANCHOR
  --validation-max-signals-per-validator VALIDATION_MAX_SIGNALS_PER_VALIDATOR
  --validation-max-signals-per-run VALIDATION_MAX_SIGNALS_PER_RUN
  --validation-max-query-seconds VALIDATION_MAX_QUERY_SECONDS
  --validation-max-raw-payload-bytes VALIDATION_MAX_RAW_PAYLOAD_BYTES
  --validation-allow-large-local-scan
  --json
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/run.py:15
parser.add_argument("--query")
# src/code_engine/cli/run.py:16
parser.add_argument("--rebuild-from-run", type=Path)
# src/code_engine/cli/run.py:17
parser.add_argument("--rebuild-stages", default="graph,hypothesis,report")
# src/code_engine/cli/run.py:18
parser.add_argument("--output-run-suffix", default="rebuilt_graph_gate")
# src/code_engine/cli/run.py:19
parser.add_argument("--external-data-root", type=Path, default=Path("data/external"))
# src/code_engine/cli/run.py:20
parser.add_argument("--enable-lincs-local-validation", action="store_true")
# src/code_engine/cli/run.py:21
parser.add_argument("--lincs-dataset", default="GSE70138")
# src/code_engine/cli/run.py:22
parser.add_argument("--case-profile", type=Path)
# src/code_engine/cli/run.py:23
parser.add_argument("--enable-fulltext-confirmation", action="store_true")
# src/code_engine/cli/run.py:24
parser.add_argument("--fulltext-max-papers", type=int, default=20)
# src/code_engine/cli/run.py:25
parser.add_argument("--fulltext-max-sections-per-paper", type=int, default=12)
# src/code_engine/cli/run.py:26
parser.add_argument("--fulltext-max-chunks-per-paper", type=int, default=24)
# src/code_engine/cli/run.py:27
parser.add_argument("--fulltext-max-chars-per-chunk", type=int, default=6000)
# src/code_engine/cli/run.py:28
parser.add_argument("--fulltext-max-total-chunks", type=int, default=200)
# src/code_engine/cli/run.py:29
parser.add_argument("--fulltext-l1-read-timeout-seconds", type=float, default=240)
# src/code_engine/cli/run.py:30
parser.add_argument("--fulltext-l1-max-retries", type=int, default=1)
# src/code_engine/cli/run.py:31
parser.add_argument("--fulltext-l1-max-tokens", type=int)
# src/code_engine/cli/run.py:32
parser.add_argument("--fulltext-include-near-conflicts", action="store_true")
# src/code_engine/cli/run.py:33
parser.add_argument("--resume", type=Path)
# src/code_engine/cli/run.py:34
parser.add_argument("--run-dir", type=Path)
# src/code_engine/cli/run.py:35
parser.add_argument("--until", choices=STEP_ORDER, default="report")
# src/code_engine/cli/run.py:37
mode.add_argument("--dry-run", action="store_true")
# src/code_engine/cli/run.py:38
mode.add_argument("--execute", action="store_true")
# src/code_engine/cli/run.py:40
api.add_argument("--api", action="store_true")
# src/code_engine/cli/run.py:41
api.add_argument("--no-api", action="store_true")
# src/code_engine/cli/run.py:43
network.add_argument("--network", action="store_true")
# src/code_engine/cli/run.py:44
network.add_argument("--no-network", action="store_true")
# src/code_engine/cli/run.py:45
parser.add_argument("--max-papers", type=int)
# src/code_engine/cli/run.py:46
parser.add_argument("--diversify-acquisition", action="store_true")
# src/code_engine/cli/run.py:47
parser.add_argument("--per-query-max-results", type=int)
# src/code_engine/cli/run.py:48
parser.add_argument("--per-query-group-max-results", action="append", default=[], metavar="GROUP=N")
# src/code_engine/cli/run.py:49
parser.add_argument("--reserve-query-group", action="append", default=[], metavar="GROUP=N")
# src/code_engine/cli/run.py:50
parser.add_argument("--paper-year-from", type=int)
# src/code_engine/cli/run.py:51
parser.add_argument("--paper-year-to", type=int)
# src/code_engine/cli/run.py:52
parser.add_argument("--temporal-role", choices=("discovery", "validation", "unrestricted"), default="unrestricted")
# src/code_engine/cli/run.py:53
parser.add_argument("--pubmed-date-syntax", choices=("pdat_range", "date_publication_range"), default="pdat_range")
# src/code_engine/cli/run.py:54
parser.add_argument("--save-search-plan", type=Path)
# src/code_engine/cli/run.py:55
parser.add_argument("--search-plan-file", type=Path)
# src/code_engine/cli/run.py:56
parser.add_argument("--freeze-search-plan", action="store_true")
# src/code_engine/cli/run.py:57
parser.add_argument("--replay-search-plan", action="store_true")
# src/code_engine/cli/run.py:58
parser.add_argument("--fail-if-search-plan-drift", action="store_true")
# src/code_engine/cli/run.py:59
parser.add_argument("--allow-legacy", action="store_true")
# src/code_engine/cli/run.py:60
parser.add_argument("--allow-uncertain-intake", action="store_true")
# src/code_engine/cli/run.py:61
parser.add_argument("--allow-deterministic-search-fallback", action="store_true")
# src/code_engine/cli/run.py:62
parser.add_argument("--disable-llm-search-intent", action="store_true")
# src/code_engine/cli/run.py:63
parser.add_argument("--semantic-confidence-threshold", type=float, default=0.6)
# src/code_engine/cli/run.py:65
entity_network.add_argument("--entity-network-lookup", action="store_true")
# src/code_engine/cli/run.py:66
entity_network.add_argument("--no-entity-network-lookup", action="store_true")
# src/code_engine/cli/run.py:68
entity_llm.add_argument("--entity-llm-proposer", action="store_true")
# src/code_engine/cli/run.py:69
entity_llm.add_argument("--no-entity-llm-proposer", action="store_true")
# src/code_engine/cli/run.py:71
entity_cleaner.add_argument("--entity-llm-cleaner", action="store_true")
# src/code_engine/cli/run.py:72
entity_cleaner.add_argument("--no-entity-llm-cleaner", action="store_true")
# src/code_engine/cli/run.py:73
parser.add_argument("--entity-resolution-policy")
# src/code_engine/cli/run.py:74
parser.add_argument("--entity-registry-path", type=Path)
# src/code_engine/cli/run.py:75
parser.add_argument("--pilot-profile", choices=("ketamine",))
# src/code_engine/cli/run.py:76
parser.add_argument(
        "--l1-mode",
        choices=("abstract_screening", "progressive_fulltext", "fulltext_oracle", "legacy"),
        default="abstract_screening",
    )
# src/code_engine/cli/run.py:82
fulltext.add_argument("--enable-fulltext-escalation", action="store_true")
# src/code_engine/cli/run.py:83
fulltext.add_argument("--no-fulltext-escalation", action="store_true")
# src/code_engine/cli/run.py:84
parser.add_argument("--fulltext-escalation-trigger", choices=("conflict_entropy",), default="conflict_entropy")
# src/code_engine/cli/run.py:85
parser.add_argument("--min-abstract-conflict-entropy", type=float, default=0.65)
# src/code_engine/cli/run.py:86
parser.add_argument("--min-abstract-evidence-count", type=int, default=3)
# src/code_engine/cli/run.py:87
parser.add_argument("--max-fulltext-papers-per-conflict", type=int, default=5)
# src/code_engine/cli/run.py:88
parser.add_argument("--max-sections-per-paper", type=int, default=5)
# src/code_engine/cli/run.py:89
parser.add_argument("--max-spans-per-paper", type=int, default=8)
# src/code_engine/cli/run.py:90
parser.add_argument("--max-l1-calls-per-prompt", type=int)
# src/code_engine/cli/run.py:91
parser.add_argument("--max-l1-input-tokens-per-prompt", type=int)
# src/code_engine/cli/run.py:92
parser.add_argument("--l1-budget-usd", type=float)
# src/code_engine/cli/run.py:93
parser.add_argument("--l1-pricing-profile", default="deepseek_default")
# src/code_engine/cli/run.py:94
parser.add_argument("--l1-provider", choices=("deepseek",))
# src/code_engine/cli/run.py:95
parser.add_argument("--l1-model")
# src/code_engine/cli/run.py:96
parser.add_argument("--l1-read-timeout-seconds", type=float)
# src/code_engine/cli/run.py:97
parser.add_argument("--l1-connect-timeout-seconds", type=float)
# src/code_engine/cli/run.py:98
parser.add_argument("--l1-max-retries", type=int)
# src/code_engine/cli/run.py:99
parser.add_argument("--allow-budget-overrun", action="store_true")
# src/code_engine/cli/run.py:100
parser.add_argument("--global-corpus-dir", type=Path)
# src/code_engine/cli/run.py:102
registry.add_argument("--enable-paper-registry", action="store_true", default=True)
# src/code_engine/cli/run.py:103
registry.add_argument("--no-paper-registry", action="store_true")
# src/code_engine/cli/run.py:105
corpus_update.add_argument("--update-global-corpus", action="store_true")
# src/code_engine/cli/run.py:106
corpus_update.add_argument("--no-update-global-corpus", action="store_true")
# src/code_engine/cli/run.py:107
parser.add_argument("--allow-title-hash-paper-merge", action="store_true")
# src/code_engine/cli/run.py:109
task_cache.add_argument("--enable-l1-task-cache", action="store_true", default=True)
# src/code_engine/cli/run.py:110
task_cache.add_argument("--no-l1-task-cache", action="store_true")
# src/code_engine/cli/run.py:111
parser.add_argument("--allow-compatible-l1-task-reuse", action="store_true")
# src/code_engine/cli/run.py:112
parser.add_argument("--force-reprocess-l1", action="store_true")
# src/code_engine/cli/run.py:113
parser.add_argument("--force-reprocess-paper", action="append", default=[])
# src/code_engine/cli/run.py:115
paper_cache.add_argument("--enable-paper-artifact-cache", action="store_true", default=True)
# src/code_engine/cli/run.py:116
paper_cache.add_argument("--no-cross-batch-paper-cache", action="store_true")
# src/code_engine/cli/run.py:117
parser.add_argument(
        "--paper-artifact-cache-index", type=Path,
        default=Path("data/index/paper_artifact_cache/paper_artifact_cache_index.jsonl"),
    )
# src/code_engine/cli/run.py:121
parser.add_argument("--build-paper-artifact-cache-from-runs", action="store_true")
# src/code_engine/cli/run.py:123
merge.add_argument("--merge-knowledge-store", action="store_true", default=True)
# src/code_engine/cli/run.py:124
merge.add_argument("--no-merge-knowledge-store", action="store_true")
# src/code_engine/cli/run.py:126
global_merge.add_argument("--update-global-knowledge-store", action="store_true")
# src/code_engine/cli/run.py:127
global_merge.add_argument("--no-update-global-knowledge-store", action="store_true")
# src/code_engine/cli/run.py:129
coverage.add_argument("--coverage-precheck", action="store_true")
# src/code_engine/cli/run.py:130
coverage.add_argument("--no-coverage-precheck", action="store_true")
# src/code_engine/cli/run.py:131
parser.add_argument("--coverage-threshold", type=float, default=0.75)
# src/code_engine/cli/run.py:132
parser.add_argument("--allow-coverage-short-circuit", action="store_true")
# src/code_engine/cli/run.py:134
timeline.add_argument("--enable-conflict-timeline", action="store_true", default=True)
# src/code_engine/cli/run.py:135
timeline.add_argument("--no-conflict-timeline", action="store_true")
# src/code_engine/cli/run.py:136
parser.add_argument("--timeline-cutoff-year", type=int)
# src/code_engine/cli/run.py:137
parser.add_argument("--timeline-window-size", type=int, default=5)
# src/code_engine/cli/run.py:138
parser.add_argument("--timeline-min-conflict-papers", type=int, default=3)
# src/code_engine/cli/run.py:139
parser.add_argument("--timeline-min-later-papers", type=int, default=1)
# src/code_engine/cli/run.py:141
evidence_graph.add_argument("--enable-evidence-graph", action="store_true", default=True)
# src/code_engine/cli/run.py:142
evidence_graph.add_argument("--no-evidence-graph", action="store_true")
# src/code_engine/cli/run.py:143
parser.add_argument("--evidence-graph-min-conflict-papers", type=int, default=2)
# src/code_engine/cli/run.py:144
parser.add_argument("--evidence-graph-conflict-entropy-threshold", type=float, default=0.55)
# src/code_engine/cli/run.py:145
parser.add_argument("--evidence-graph-max-edges", type=int)
# src/code_engine/cli/run.py:147
external_validation.add_argument("--external-validation", action="store_true")
# src/code_engine/cli/run.py:148
external_validation.add_argument("--no-external-validation", action="store_true")
# src/code_engine/cli/run.py:149
parser.add_argument("--validation-query-mode", choices=("auto", "local_index", "remote_api", "cache_only", "disabled"), default="auto")
# src/code_engine/cli/run.py:150
parser.add_argument("--validation-index-dir")
# src/code_engine/cli/run.py:151
parser.add_argument("--validation-cache-dir")
# src/code_engine/cli/run.py:152
parser.add_argument("--validation-cache-only", action="store_true")
# src/code_engine/cli/run.py:153
parser.add_argument("--validation-disable-cache", action="store_true")
# src/code_engine/cli/run.py:154
parser.add_argument("--validation-validator", action="append", dest="validation_validators")
# src/code_engine/cli/run.py:155
parser.add_argument("--max-validation-validators-per-question", type=int, default=4)
# src/code_engine/cli/run.py:156
parser.add_argument("--validation-max-memory-mb", type=int, default=4096)
# src/code_engine/cli/run.py:157
parser.add_argument("--validation-max-records-per-validator", type=int, default=100)
# src/code_engine/cli/run.py:158
parser.add_argument("--validation-max-records-per-anchor", type=int, default=200)
# src/code_engine/cli/run.py:159
parser.add_argument("--validation-max-signals-per-validator", type=int, default=30)
# src/code_engine/cli/run.py:160
parser.add_argument("--validation-max-signals-per-run", type=int, default=200)
# src/code_engine/cli/run.py:161
parser.add_argument("--validation-max-query-seconds", type=int, default=30)
# src/code_engine/cli/run.py:162
parser.add_argument("--validation-max-raw-payload-bytes", type=int, default=5_000_000)
# src/code_engine/cli/run.py:163
parser.add_argument("--validation-allow-large-local-scan", action="store_true")
# src/code_engine/cli/run.py:164
parser.add_argument("--json", action="store_true", dest="json_output")
```

### `run_case`

- **Command**：`python -m code_engine.cli.run_case`
- **Purpose**：基础科学 pipeline、domain rebuild、bundle；不是完整 Atlas 流程。
- **Required arguments**：`p.add_argument("--case-profile",type=Path,required=True)`；`p.add_argument("--search-plan-file",type=Path,required=True)`
- **Optional arguments**：`p.add_argument("--external-data-root",type=Path,default=Path("data/external"))`；`p.add_argument("--api",action="store_true")`；`p.add_argument("--network",action="store_true")`；`p.add_argument("--max-papers",type=int,default=60)`；`p.add_argument("--temporal-role",default="discovery",choices=("discovery","validation","unrestricted"))`；`p.add_argument("--l1-read-timeout-seconds",type=float,default=180)`；`p.add_argument("--l1-max-retries",type=int,default=2)`；`p.add_argument("--output-case-bundle-root",type=Path,default=Path("case_bundles"))`；`p.add_argument("--output-run-suffix")`；`p.add_argument("--dry-run",action="store_true")`；`p.add_argument("--stop-after-readiness",action="store_true")`；`p.add_argument("--allow-warnings",action="store_true")`；`p.add_argument("--fail-if-required-validator-unavailable",action="store_true")`；`p.add_argument("--no-write-audit",action="store_true")`；`ft.add_argument("--enable-fulltext-confirmation",action="store_true",help="Enable strict-conflict confirmation and automatic discovery escalation for discovery-mode cases.")`；`ft.add_argument("--disable-fulltext-confirmation",action="store_true")`；`discovery.add_argument("--enable-fulltext-discovery-escalation",action="store_true",help="Explicitly enable discovery-mode PMC OA escalation.")`；`discovery.add_argument("--disable-fulltext-discovery-escalation",action="store_true",help="Disable discovery escalation even when fulltext confirmation is enabled.")`；`p.add_argument("--fulltext-source",choices=("pmc_oa",),default="pmc_oa")`；`p.add_argument("--fulltext-max-papers",type=int,default=20)`；`p.add_argument("--fulltext-include-near-conflicts",action="store_true")`；`p.add_argument("--fulltext-max-sections-per-paper",type=int,default=12)`；`p.add_argument("--fulltext-max-chunks-per-paper",type=int,default=24)`；`p.add_argument("--fulltext-max-chars-per-chunk",type=int,default=6000)`；`p.add_argument("--fulltext-max-total-chunks",type=int,default=200)`；`p.add_argument("--fulltext-l1-read-timeout-seconds",type=float,default=240)`；`p.add_argument("--fulltext-l1-max-retries",type=int,default=1)`；`p.add_argument("--fulltext-l1-max-tokens",type=int)`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`NCBI_TOOL`、`NCBI_EMAIL`、`NCBI_API_KEY`。本模块直接读取：L1_PROVIDER、MODEL_NAME。
- **Source file**：[src/code_engine/cli/run_case.py](../src/code_engine/cli/run_case.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.run_case --help`，exit 0；业务未执行。
- **Execution side effects**：写 run/state/artifacts/reports/cache/bundle；execute/api/network 可检索、下载及付费；部分路径可触发发布，不能将 dry-run 当无文件写入。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: run_case.py [-h] --case-profile CASE_PROFILE --search-plan-file
                   SEARCH_PLAN_FILE [--external-data-root EXTERNAL_DATA_ROOT]
                   [--api] [--network] [--max-papers MAX_PAPERS]
                   [--temporal-role {discovery,validation,unrestricted}]
                   [--l1-read-timeout-seconds L1_READ_TIMEOUT_SECONDS]
                   [--l1-max-retries L1_MAX_RETRIES]
                   [--output-case-bundle-root OUTPUT_CASE_BUNDLE_ROOT]
                   [--output-run-suffix OUTPUT_RUN_SUFFIX] [--dry-run]
                   [--stop-after-readiness] [--allow-warnings]
                   [--fail-if-required-validator-unavailable]
                   [--no-write-audit]
                   [--enable-fulltext-confirmation | --disable-fulltext-confirmation]
                   [--enable-fulltext-discovery-escalation | --disable-fulltext-discovery-escalation]
                   [--fulltext-source {pmc_oa}]
                   [--fulltext-max-papers FULLTEXT_MAX_PAPERS]
                   [--fulltext-include-near-conflicts]
                   [--fulltext-max-sections-per-paper FULLTEXT_MAX_SECTIONS_PER_PAPER]
                   [--fulltext-max-chunks-per-paper FULLTEXT_MAX_CHUNKS_PER_PAPER]
                   [--fulltext-max-chars-per-chunk FULLTEXT_MAX_CHARS_PER_CHUNK]
                   [--fulltext-max-total-chunks FULLTEXT_MAX_TOTAL_CHUNKS]
                   [--fulltext-l1-read-timeout-seconds FULLTEXT_L1_READ_TIMEOUT_SECONDS]
                   [--fulltext-l1-max-retries FULLTEXT_L1_MAX_RETRIES]
                   [--fulltext-l1-max-tokens FULLTEXT_L1_MAX_TOKENS]

Run one domain-aware case end to end

options:
  -h, --help            show this help message and exit
  --case-profile CASE_PROFILE
  --search-plan-file SEARCH_PLAN_FILE
  --external-data-root EXTERNAL_DATA_ROOT
  --api
  --network
  --max-papers MAX_PAPERS
  --temporal-role {discovery,validation,unrestricted}
  --l1-read-timeout-seconds L1_READ_TIMEOUT_SECONDS
  --l1-max-retries L1_MAX_RETRIES
  --output-case-bundle-root OUTPUT_CASE_BUNDLE_ROOT
  --output-run-suffix OUTPUT_RUN_SUFFIX
  --dry-run
  --stop-after-readiness
  --allow-warnings
  --fail-if-required-validator-unavailable
  --no-write-audit
  --enable-fulltext-confirmation
                        Enable strict-conflict confirmation and automatic
                        discovery escalation for discovery-mode cases.
  --disable-fulltext-confirmation
  --enable-fulltext-discovery-escalation
                        Explicitly enable discovery-mode PMC OA escalation.
  --disable-fulltext-discovery-escalation
                        Disable discovery escalation even when fulltext
                        confirmation is enabled.
  --fulltext-source {pmc_oa}
  --fulltext-max-papers FULLTEXT_MAX_PAPERS
  --fulltext-include-near-conflicts
  --fulltext-max-sections-per-paper FULLTEXT_MAX_SECTIONS_PER_PAPER
  --fulltext-max-chunks-per-paper FULLTEXT_MAX_CHUNKS_PER_PAPER
  --fulltext-max-chars-per-chunk FULLTEXT_MAX_CHARS_PER_CHUNK
  --fulltext-max-total-chunks FULLTEXT_MAX_TOTAL_CHUNKS
  --fulltext-l1-read-timeout-seconds FULLTEXT_L1_READ_TIMEOUT_SECONDS
  --fulltext-l1-max-retries FULLTEXT_L1_MAX_RETRIES
  --fulltext-l1-max-tokens FULLTEXT_L1_MAX_TOKENS
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/run_case.py:14
p.add_argument("--case-profile",type=Path,required=True)
# src/code_engine/cli/run_case.py:14
p.add_argument("--search-plan-file",type=Path,required=True)
# src/code_engine/cli/run_case.py:14
p.add_argument("--external-data-root",type=Path,default=Path("data/external"))
# src/code_engine/cli/run_case.py:15
p.add_argument("--api",action="store_true")
# src/code_engine/cli/run_case.py:15
p.add_argument("--network",action="store_true")
# src/code_engine/cli/run_case.py:15
p.add_argument("--max-papers",type=int,default=60)
# src/code_engine/cli/run_case.py:15
p.add_argument("--temporal-role",default="discovery",choices=("discovery","validation","unrestricted"))
# src/code_engine/cli/run_case.py:16
p.add_argument("--l1-read-timeout-seconds",type=float,default=180)
# src/code_engine/cli/run_case.py:16
p.add_argument("--l1-max-retries",type=int,default=2)
# src/code_engine/cli/run_case.py:16
p.add_argument("--output-case-bundle-root",type=Path,default=Path("case_bundles"))
# src/code_engine/cli/run_case.py:16
p.add_argument("--output-run-suffix")
# src/code_engine/cli/run_case.py:17
p.add_argument("--dry-run",action="store_true")
# src/code_engine/cli/run_case.py:17
p.add_argument("--stop-after-readiness",action="store_true")
# src/code_engine/cli/run_case.py:17
p.add_argument("--allow-warnings",action="store_true")
# src/code_engine/cli/run_case.py:17
p.add_argument("--fail-if-required-validator-unavailable",action="store_true")
# src/code_engine/cli/run_case.py:17
p.add_argument("--no-write-audit",action="store_true")
# src/code_engine/cli/run_case.py:18
ft.add_argument("--enable-fulltext-confirmation",action="store_true",help="Enable strict-conflict confirmation and automatic discovery escalation for discovery-mode cases.")
# src/code_engine/cli/run_case.py:18
ft.add_argument("--disable-fulltext-confirmation",action="store_true")
# src/code_engine/cli/run_case.py:19
discovery.add_argument("--enable-fulltext-discovery-escalation",action="store_true",help="Explicitly enable discovery-mode PMC OA escalation.")
# src/code_engine/cli/run_case.py:19
discovery.add_argument("--disable-fulltext-discovery-escalation",action="store_true",help="Disable discovery escalation even when fulltext confirmation is enabled.")
# src/code_engine/cli/run_case.py:20
p.add_argument("--fulltext-source",choices=("pmc_oa",),default="pmc_oa")
# src/code_engine/cli/run_case.py:20
p.add_argument("--fulltext-max-papers",type=int,default=20)
# src/code_engine/cli/run_case.py:20
p.add_argument("--fulltext-include-near-conflicts",action="store_true")
# src/code_engine/cli/run_case.py:21
p.add_argument("--fulltext-max-sections-per-paper",type=int,default=12)
# src/code_engine/cli/run_case.py:21
p.add_argument("--fulltext-max-chunks-per-paper",type=int,default=24)
# src/code_engine/cli/run_case.py:21
p.add_argument("--fulltext-max-chars-per-chunk",type=int,default=6000)
# src/code_engine/cli/run_case.py:21
p.add_argument("--fulltext-max-total-chunks",type=int,default=200)
# src/code_engine/cli/run_case.py:21
p.add_argument("--fulltext-l1-read-timeout-seconds",type=float,default=240)
# src/code_engine/cli/run_case.py:21
p.add_argument("--fulltext-l1-max-retries",type=int,default=1)
# src/code_engine/cli/run_case.py:21
p.add_argument("--fulltext-l1-max-tokens",type=int)
```

### `run_case_batch`

- **Command**：`python -m code_engine.cli.run_case_batch`
- **Purpose**：批量基础 case 执行。
- **Required arguments**：`p.add_argument("--output-root",type=Path,required=True)`
- **Optional arguments**：`p.add_argument("--generated-case-root",type=Path,default=Path("configs/generated_cases"))`；`p.add_argument("--case-ids")`；`p.add_argument("--case-inventory",type=Path)`；`p.add_argument("--external-data-root",type=Path,default=Path("data/external"))`；`p.add_argument("--pipeline",choices=("case-to-atlas","base-only"),default="case-to-atlas",         help="case-to-atlas runs the current System A -> Atlas DAG; base-only preserves the legacy run_case bundle path.")`；`p.add_argument("--api",action=argparse.BooleanOptionalAction,default=False)`；`p.add_argument("--network",action=argparse.BooleanOptionalAction,default=False)`；`p.add_argument("--entity-llm-cleaner",action=argparse.BooleanOptionalAction,default=False)`；`p.add_argument("--database-url",default="sqlite:///data/code_atlas.db")`；`p.add_argument("--runs-root",type=Path,default=Path("runs"))`；`p.add_argument("--system-b-output-root",type=Path,default=Path("system_b_outputs/system_a_sync"))`；`p.add_argument("--reuse-only",action="store_true")`；`p.add_argument("--force-stage",action="append",default=[])`；`p.add_argument("--from-stage")`；`p.add_argument("--to-stage")`；`p.add_argument("--stop-after")`；`p.add_argument("--no-atlas-sync",action="store_true")`；`p.add_argument("--no-publish-handoff",action="store_true")`；`p.add_argument("--enable-fulltext-confirmation",action="store_true")`；`p.add_argument("--max-workers",type=int,default=1)`；`p.add_argument("--l1-concurrency",type=int,default=1)`；`p.add_argument("--pubmed-concurrency",type=int,default=1)`；`p.add_argument("--validator-concurrency",type=int,default=1)`；`p.add_argument("--case-start-stagger-seconds",type=float,default=0)`；`p.add_argument("--max-retries",type=int,default=0)`；`p.add_argument("--retry-backoff-seconds",type=float,default=30)`；`p.add_argument("--resume",action="store_true")`；`p.add_argument("--overwrite-bundles",action="store_true")`；`p.add_argument("--allow-degraded-intake",action="store_true")`；`p.add_argument("--allow-narrow-discovery-plan",action="store_true")`；`p.add_argument("--fail-fast",action="store_true")`；`p.add_argument("--dry-run",action="store_true")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`NCBI_TOOL`、`NCBI_EMAIL`、`NCBI_API_KEY`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/run_case_batch.py](../src/code_engine/cli/run_case_batch.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.run_case_batch --help`，exit 0；业务未执行。
- **Execution side effects**：写 run/state/artifacts/reports/cache/bundle；execute/api/network 可检索、下载及付费；部分路径可触发发布，不能将 dry-run 当无文件写入。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: run_case_batch.py [-h] [--generated-case-root GENERATED_CASE_ROOT]
                         [--case-ids CASE_IDS]
                         [--case-inventory CASE_INVENTORY]
                         [--external-data-root EXTERNAL_DATA_ROOT]
                         [--pipeline {case-to-atlas,base-only}]
                         [--api | --no-api] [--network | --no-network]
                         [--entity-llm-cleaner | --no-entity-llm-cleaner]
                         [--database-url DATABASE_URL] [--runs-root RUNS_ROOT]
                         [--system-b-output-root SYSTEM_B_OUTPUT_ROOT]
                         [--reuse-only] [--force-stage FORCE_STAGE]
                         [--from-stage FROM_STAGE] [--to-stage TO_STAGE]
                         [--stop-after STOP_AFTER] [--no-atlas-sync]
                         [--no-publish-handoff]
                         [--enable-fulltext-confirmation]
                         [--max-workers MAX_WORKERS]
                         [--l1-concurrency L1_CONCURRENCY]
                         [--pubmed-concurrency PUBMED_CONCURRENCY]
                         [--validator-concurrency VALIDATOR_CONCURRENCY]
                         [--case-start-stagger-seconds CASE_START_STAGGER_SECONDS]
                         [--max-retries MAX_RETRIES]
                         [--retry-backoff-seconds RETRY_BACKOFF_SECONDS]
                         [--resume] [--overwrite-bundles]
                         [--allow-degraded-intake]
                         [--allow-narrow-discovery-plan] [--fail-fast]
                         [--dry-run] --output-root OUTPUT_ROOT

Run generated modern case packages with safe bounded concurrency.

options:
  -h, --help            show this help message and exit
  --generated-case-root GENERATED_CASE_ROOT
  --case-ids CASE_IDS
  --case-inventory CASE_INVENTORY
  --external-data-root EXTERNAL_DATA_ROOT
  --pipeline {case-to-atlas,base-only}
                        case-to-atlas runs the current System A -> Atlas DAG;
                        base-only preserves the legacy run_case bundle path.
  --api, --no-api
  --network, --no-network
  --entity-llm-cleaner, --no-entity-llm-cleaner
  --database-url DATABASE_URL
  --runs-root RUNS_ROOT
  --system-b-output-root SYSTEM_B_OUTPUT_ROOT
  --reuse-only
  --force-stage FORCE_STAGE
  --from-stage FROM_STAGE
  --to-stage TO_STAGE
  --stop-after STOP_AFTER
  --no-atlas-sync
  --no-publish-handoff
  --enable-fulltext-confirmation
  --max-workers MAX_WORKERS
  --l1-concurrency L1_CONCURRENCY
  --pubmed-concurrency PUBMED_CONCURRENCY
  --validator-concurrency VALIDATOR_CONCURRENCY
  --case-start-stagger-seconds CASE_START_STAGGER_SECONDS
  --max-retries MAX_RETRIES
  --retry-backoff-seconds RETRY_BACKOFF_SECONDS
  --resume
  --overwrite-bundles
  --allow-degraded-intake
  --allow-narrow-discovery-plan
  --fail-fast
  --dry-run
  --output-root OUTPUT_ROOT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/run_case_batch.py:27
p.add_argument("--generated-case-root",type=Path,default=Path("configs/generated_cases"))
# src/code_engine/cli/run_case_batch.py:27
p.add_argument("--case-ids")
# src/code_engine/cli/run_case_batch.py:28
p.add_argument("--case-inventory",type=Path)
# src/code_engine/cli/run_case_batch.py:28
p.add_argument("--external-data-root",type=Path,default=Path("data/external"))
# src/code_engine/cli/run_case_batch.py:29
p.add_argument("--pipeline",choices=("case-to-atlas","base-only"),default="case-to-atlas",
        help="case-to-atlas runs the current System A -> Atlas DAG; base-only preserves the legacy run_case bundle path.")
# src/code_engine/cli/run_case_batch.py:31
p.add_argument("--api",action=argparse.BooleanOptionalAction,default=False)
# src/code_engine/cli/run_case_batch.py:31
p.add_argument("--network",action=argparse.BooleanOptionalAction,default=False)
# src/code_engine/cli/run_case_batch.py:32
p.add_argument("--entity-llm-cleaner",action=argparse.BooleanOptionalAction,default=False)
# src/code_engine/cli/run_case_batch.py:33
p.add_argument("--database-url",default="sqlite:///data/code_atlas.db")
# src/code_engine/cli/run_case_batch.py:33
p.add_argument("--runs-root",type=Path,default=Path("runs"))
# src/code_engine/cli/run_case_batch.py:34
p.add_argument("--system-b-output-root",type=Path,default=Path("system_b_outputs/system_a_sync"))
# src/code_engine/cli/run_case_batch.py:35
p.add_argument("--reuse-only",action="store_true")
# src/code_engine/cli/run_case_batch.py:35
p.add_argument("--force-stage",action="append",default=[])
# src/code_engine/cli/run_case_batch.py:36
p.add_argument("--from-stage")
# src/code_engine/cli/run_case_batch.py:36
p.add_argument("--to-stage")
# src/code_engine/cli/run_case_batch.py:36
p.add_argument("--stop-after")
# src/code_engine/cli/run_case_batch.py:37
p.add_argument("--no-atlas-sync",action="store_true")
# src/code_engine/cli/run_case_batch.py:37
p.add_argument("--no-publish-handoff",action="store_true")
# src/code_engine/cli/run_case_batch.py:38
p.add_argument("--enable-fulltext-confirmation",action="store_true")
# src/code_engine/cli/run_case_batch.py:38
p.add_argument("--max-workers",type=int,default=1)
# src/code_engine/cli/run_case_batch.py:39
p.add_argument("--l1-concurrency",type=int,default=1)
# src/code_engine/cli/run_case_batch.py:39
p.add_argument("--pubmed-concurrency",type=int,default=1)
# src/code_engine/cli/run_case_batch.py:39
p.add_argument("--validator-concurrency",type=int,default=1)
# src/code_engine/cli/run_case_batch.py:40
p.add_argument("--case-start-stagger-seconds",type=float,default=0)
# src/code_engine/cli/run_case_batch.py:40
p.add_argument("--max-retries",type=int,default=0)
# src/code_engine/cli/run_case_batch.py:40
p.add_argument("--retry-backoff-seconds",type=float,default=30)
# src/code_engine/cli/run_case_batch.py:41
p.add_argument("--resume",action="store_true")
# src/code_engine/cli/run_case_batch.py:41
p.add_argument("--overwrite-bundles",action="store_true")
# src/code_engine/cli/run_case_batch.py:41
p.add_argument("--allow-degraded-intake",action="store_true")
# src/code_engine/cli/run_case_batch.py:42
p.add_argument("--allow-narrow-discovery-plan",action="store_true")
# src/code_engine/cli/run_case_batch.py:43
p.add_argument("--fail-fast",action="store_true")
# src/code_engine/cli/run_case_batch.py:43
p.add_argument("--dry-run",action="store_true")
# src/code_engine/cli/run_case_batch.py:43
p.add_argument("--output-root",type=Path,required=True)
```

### `run_case_to_atlas`

- **Command**：`python -m code_engine.cli.run_case_to_atlas`
- **Purpose**：已冻结 case 包九阶段编排、恢复及 Atlas 同步。
- **Required arguments**：`parser.add_argument("--case-id",required=True)`
- **Optional arguments**：`parser.add_argument("--case-profile",type=Path)`；`parser.add_argument("--search-plan-file",type=Path)`；`parser.add_argument("--runs-root",type=Path,default=Path("runs"))`；`parser.add_argument("--database-url",default="sqlite:///data/code_atlas.db")`；`parser.add_argument("--system-b-output-root",type=Path,default=Path("system_b_outputs/system_a_sync"))`；`parser.add_argument("--external-data-root",type=Path,default=Path("data/external"))`；`parser.add_argument("--api",action=argparse.BooleanOptionalAction,default=False)`；`parser.add_argument("--network",action=argparse.BooleanOptionalAction,default=False)`；`parser.add_argument("--entity-llm-cleaner",action=argparse.BooleanOptionalAction,default=False)`；`parser.add_argument("--offline",action="store_true")`；`parser.add_argument("--dry-run",action="store_true")`；`parser.add_argument("--reuse-only",action="store_true")`；`parser.add_argument("--resume",action=argparse.BooleanOptionalAction,default=True)`；`parser.add_argument("--force-stage",action="append",choices=STAGES,default=[])`；`parser.add_argument("--from-stage",choices=STAGES)`；`parser.add_argument("--to-stage",choices=STAGES)`；`parser.add_argument("--stop-after",choices=STAGES)`；`parser.add_argument("--no-atlas-sync",action="store_true")`；`parser.add_argument("--no-publish-handoff",action="store_true")`；`parser.add_argument("--json",action="store_true",dest="json_output")`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`NCBI_TOOL`、`NCBI_EMAIL`、`NCBI_API_KEY`、`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/run_case_to_atlas.py](../src/code_engine/cli/run_case_to_atlas.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.run_case_to_atlas --help`，exit 1；业务未执行。
- **Execution side effects**：写编排和科学产物；api/network 可付费联网；默认 handoff 会 publish+sync，可能写 DB 和 active pointers。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/run_case_to_atlas.py", line 8, in <module>
    from code_engine.orchestration import CaseToAtlasOrchestrator, CaseToAtlasRequest, OrchestrationError
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/orchestration/__init__.py", line 3, in <module>
    from .case_to_atlas import CaseToAtlasOrchestrator, OrchestrationError
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/orchestration/case_to_atlas.py", line 16, in <module>
    from code_engine.fulltext.reasoning_trace import (
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/fulltext/reasoning_trace.py", line 22, in <module>
    from code_engine.integration.atlas_handoff import canonical_json, sha256_file
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/__init__.py", line 4, in <module>
    from .atlas_publish import publish_completed_scientific_run
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/atlas_publish.py", line 20, in <module>
    from code_engine.system_b.system_a_sync import sync_system_a
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/system_a_sync.py", line 13, in <module>
    from sqlalchemy import select
ModuleNotFoundError: No module named 'sqlalchemy'
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/run_case_to_atlas.py:14
parser.add_argument("--case-id",required=True)
# src/code_engine/cli/run_case_to_atlas.py:14
parser.add_argument("--case-profile",type=Path)
# src/code_engine/cli/run_case_to_atlas.py:14
parser.add_argument("--search-plan-file",type=Path)
# src/code_engine/cli/run_case_to_atlas.py:15
parser.add_argument("--runs-root",type=Path,default=Path("runs"))
# src/code_engine/cli/run_case_to_atlas.py:15
parser.add_argument("--database-url",default="sqlite:///data/code_atlas.db")
# src/code_engine/cli/run_case_to_atlas.py:15
parser.add_argument("--system-b-output-root",type=Path,default=Path("system_b_outputs/system_a_sync"))
# src/code_engine/cli/run_case_to_atlas.py:15
parser.add_argument("--external-data-root",type=Path,default=Path("data/external"))
# src/code_engine/cli/run_case_to_atlas.py:16
parser.add_argument("--api",action=argparse.BooleanOptionalAction,default=False)
# src/code_engine/cli/run_case_to_atlas.py:16
parser.add_argument("--network",action=argparse.BooleanOptionalAction,default=False)
# src/code_engine/cli/run_case_to_atlas.py:16
parser.add_argument("--entity-llm-cleaner",action=argparse.BooleanOptionalAction,default=False)
# src/code_engine/cli/run_case_to_atlas.py:16
parser.add_argument("--offline",action="store_true")
# src/code_engine/cli/run_case_to_atlas.py:16
parser.add_argument("--dry-run",action="store_true")
# src/code_engine/cli/run_case_to_atlas.py:16
parser.add_argument("--reuse-only",action="store_true")
# src/code_engine/cli/run_case_to_atlas.py:16
parser.add_argument("--resume",action=argparse.BooleanOptionalAction,default=True)
# src/code_engine/cli/run_case_to_atlas.py:17
parser.add_argument("--force-stage",action="append",choices=STAGES,default=[])
# src/code_engine/cli/run_case_to_atlas.py:17
parser.add_argument("--from-stage",choices=STAGES)
# src/code_engine/cli/run_case_to_atlas.py:17
parser.add_argument("--to-stage",choices=STAGES)
# src/code_engine/cli/run_case_to_atlas.py:17
parser.add_argument("--stop-after",choices=STAGES)
# src/code_engine/cli/run_case_to_atlas.py:17
parser.add_argument("--no-atlas-sync",action="store_true")
# src/code_engine/cli/run_case_to_atlas.py:17
parser.add_argument("--no-publish-handoff",action="store_true")
# src/code_engine/cli/run_case_to_atlas.py:17
parser.add_argument("--json",action="store_true",dest="json_output")
```

### `run_fulltext_bridge_from_run`

- **Command**：`python -m code_engine.cli.run_fulltext_bridge_from_run`
- **Purpose**：fulltext_bridge_replay 兼容别名。
- **Required arguments**：`parser.add_argument("--case-id", required=True)`；`parser.add_argument("--source-run", required=True, type=Path)`
- **Optional arguments**：`output.add_argument("--output-run", type=Path)`；`output.add_argument("--output-root", type=Path)`；`parser.add_argument("--output-suffix")`；`parser.add_argument("--network", action="store_true")`；`parser.add_argument("--api", action="store_true")`；`parser.add_argument("--open-access-required", action="store_true", default=True)`；`parser.add_argument("--overwrite", action="store_true")`；`parser.add_argument("--fulltext-max-papers", type=int, default=20)`；`parser.add_argument("--fulltext-max-sections-per-paper", type=int, default=12)`；`parser.add_argument("--fulltext-max-chunks-per-paper", type=int, default=24)`；`parser.add_argument("--fulltext-max-chars-per-chunk", type=int, default=6000)`；`parser.add_argument("--fulltext-max-total-chunks", type=int, default=200)`；`parser.add_argument("--fulltext-l1-read-timeout-seconds", type=float, default=240)`；`parser.add_argument("--fulltext-l1-max-retries", type=int, default=1)`；`parser.add_argument("--fulltext-l1-max-tokens", type=int)`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`、`NCBI_TOOL`、`NCBI_EMAIL`、`NCBI_API_KEY`、`FULLTEXT_L1_V2_MAX_TOKENS`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/run_fulltext_bridge_from_run.py](../src/code_engine/cli/run_fulltext_bridge_from_run.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.run_fulltext_bridge_from_run --help`，exit 0；业务未执行。
- **Execution side effects**：新建/复制 replay run；network 下载 OA；api 调 L1；overwrite 可删除旧目标；限额同时作用下载选择与 L1。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: run_fulltext_bridge_from_run.py [-h] --case-id CASE_ID --source-run
                                       SOURCE_RUN
                                       [--output-run OUTPUT_RUN | --output-root OUTPUT_ROOT]
                                       [--output-suffix OUTPUT_SUFFIX]
                                       [--network] [--api]
                                       [--open-access-required] [--overwrite]
                                       [--fulltext-max-papers FULLTEXT_MAX_PAPERS]
                                       [--fulltext-max-sections-per-paper FULLTEXT_MAX_SECTIONS_PER_PAPER]
                                       [--fulltext-max-chunks-per-paper FULLTEXT_MAX_CHUNKS_PER_PAPER]
                                       [--fulltext-max-chars-per-chunk FULLTEXT_MAX_CHARS_PER_CHUNK]
                                       [--fulltext-max-total-chunks FULLTEXT_MAX_TOTAL_CHUNKS]
                                       [--fulltext-l1-read-timeout-seconds FULLTEXT_L1_READ_TIMEOUT_SECONDS]
                                       [--fulltext-l1-max-retries FULLTEXT_L1_MAX_RETRIES]
                                       [--fulltext-l1-max-tokens FULLTEXT_L1_MAX_TOKENS]

Run only fulltext candidate bridge, PMC OA retrieval, and fulltext L1 from an
existing run.

options:
  -h, --help            show this help message and exit
  --case-id CASE_ID
  --source-run SOURCE_RUN
  --output-run OUTPUT_RUN
  --output-root OUTPUT_ROOT
  --output-suffix OUTPUT_SUFFIX
  --network
  --api
  --open-access-required
  --overwrite
  --fulltext-max-papers FULLTEXT_MAX_PAPERS
  --fulltext-max-sections-per-paper FULLTEXT_MAX_SECTIONS_PER_PAPER
  --fulltext-max-chunks-per-paper FULLTEXT_MAX_CHUNKS_PER_PAPER
  --fulltext-max-chars-per-chunk FULLTEXT_MAX_CHARS_PER_CHUNK
  --fulltext-max-total-chunks FULLTEXT_MAX_TOTAL_CHUNKS
  --fulltext-l1-read-timeout-seconds FULLTEXT_L1_READ_TIMEOUT_SECONDS
  --fulltext-l1-max-retries FULLTEXT_L1_MAX_RETRIES
  --fulltext-l1-max-tokens FULLTEXT_L1_MAX_TOKENS
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/run_fulltext_bridge_from_run.py:194
parser.add_argument("--case-id", required=True)
# src/code_engine/cli/run_fulltext_bridge_from_run.py:195
parser.add_argument("--source-run", required=True, type=Path)
# src/code_engine/cli/run_fulltext_bridge_from_run.py:197
output.add_argument("--output-run", type=Path)
# src/code_engine/cli/run_fulltext_bridge_from_run.py:198
output.add_argument("--output-root", type=Path)
# src/code_engine/cli/run_fulltext_bridge_from_run.py:199
parser.add_argument("--output-suffix")
# src/code_engine/cli/run_fulltext_bridge_from_run.py:200
parser.add_argument("--network", action="store_true")
# src/code_engine/cli/run_fulltext_bridge_from_run.py:201
parser.add_argument("--api", action="store_true")
# src/code_engine/cli/run_fulltext_bridge_from_run.py:202
parser.add_argument("--open-access-required", action="store_true", default=True)
# src/code_engine/cli/run_fulltext_bridge_from_run.py:203
parser.add_argument("--overwrite", action="store_true")
# src/code_engine/cli/run_fulltext_bridge_from_run.py:204
parser.add_argument("--fulltext-max-papers", type=int, default=20)
# src/code_engine/cli/run_fulltext_bridge_from_run.py:205
parser.add_argument("--fulltext-max-sections-per-paper", type=int, default=12)
# src/code_engine/cli/run_fulltext_bridge_from_run.py:206
parser.add_argument("--fulltext-max-chunks-per-paper", type=int, default=24)
# src/code_engine/cli/run_fulltext_bridge_from_run.py:207
parser.add_argument("--fulltext-max-chars-per-chunk", type=int, default=6000)
# src/code_engine/cli/run_fulltext_bridge_from_run.py:208
parser.add_argument("--fulltext-max-total-chunks", type=int, default=200)
# src/code_engine/cli/run_fulltext_bridge_from_run.py:209
parser.add_argument("--fulltext-l1-read-timeout-seconds", type=float, default=240)
# src/code_engine/cli/run_fulltext_bridge_from_run.py:210
parser.add_argument("--fulltext-l1-max-retries", type=int, default=1)
# src/code_engine/cli/run_fulltext_bridge_from_run.py:211
parser.add_argument("--fulltext-l1-max-tokens", type=int)
```

### `system_b_audit_clean_kg`

- **Command**：`python -m code_engine.cli.system_b_audit_clean_kg`
- **Purpose**：审计 clean KG。
- **Required arguments**：`p.add_argument("--clean-kg-root", required=True)`；`p.add_argument("--output-root", required=True)`
- **Optional arguments**：`p.add_argument("--top-n", type=int, default=50)`；`p.add_argument("--write-csv", action=argparse.BooleanOptionalAction, default=True)`；`p.add_argument("--write-json", action=argparse.BooleanOptionalAction, default=True)`；`p.add_argument("--overwrite", action="store_true")`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/system_b_audit_clean_kg.py](../src/code_engine/cli/system_b_audit_clean_kg.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.system_b_audit_clean_kg --help`，exit 0；业务未执行。
- **Execution side effects**：读取输入，生成检查/审计/汇总报告；不等于正式科学执行。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: system_b_audit_clean_kg.py [-h] --clean-kg-root CLEAN_KG_ROOT
                                  --output-root OUTPUT_ROOT [--top-n TOP_N]
                                  [--write-csv | --no-write-csv]
                                  [--write-json | --no-write-json]
                                  [--overwrite]

options:
  -h, --help            show this help message and exit
  --clean-kg-root CLEAN_KG_ROOT
  --output-root OUTPUT_ROOT
  --top-n TOP_N
  --write-csv, --no-write-csv
  --write-json, --no-write-json
  --overwrite
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/system_b_audit_clean_kg.py:7
p.add_argument("--clean-kg-root", required=True)
# src/code_engine/cli/system_b_audit_clean_kg.py:7
p.add_argument("--output-root", required=True)
# src/code_engine/cli/system_b_audit_clean_kg.py:7
p.add_argument("--top-n", type=int, default=50)
# src/code_engine/cli/system_b_audit_clean_kg.py:7
p.add_argument("--write-csv", action=argparse.BooleanOptionalAction, default=True)
# src/code_engine/cli/system_b_audit_clean_kg.py:7
p.add_argument("--write-json", action=argparse.BooleanOptionalAction, default=True)
# src/code_engine/cli/system_b_audit_clean_kg.py:7
p.add_argument("--overwrite", action="store_true")
```

### `system_b_build_clean_kg`

- **Command**：`python -m code_engine.cli.system_b_build_clean_kg`
- **Purpose**：从 bundle 构建 clean KG。
- **Required arguments**：`parser.add_argument("--bundle-root", action="append", required=True)`；`parser.add_argument("--output-root", required=True)`
- **Optional arguments**：`parser.add_argument("--include-review-queue")`；`parser.add_argument("--max-chain-depth", type=int, default=3)`；`parser.add_argument("--min-evidence-count", type=int, default=1)`；`parser.add_argument("--write-jsonl", action=argparse.BooleanOptionalAction, default=True)`；`parser.add_argument("--write-csv", action=argparse.BooleanOptionalAction, default=True)`；`parser.add_argument("--overwrite", action="store_true")`；`parser.add_argument("--max-display-entities", type=int, default=500)`；`parser.add_argument("--max-display-triples", type=int, default=500)`；`parser.add_argument("--max-display-chains", type=int, default=1500)`；`parser.add_argument("--max-display-triples-per-case", type=int, default=150)`；`parser.add_argument("--max-display-chains-per-case", type=int, default=300)`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/system_b_build_clean_kg.py](../src/code_engine/cli/system_b_build_clean_kg.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.system_b_build_clean_kg --help`，exit 0；业务未执行。
- **Execution side effects**：写文件式导入/展示 KG/review queue，不等于已写正式 DB 或已分配审核。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: system_b_build_clean_kg.py [-h] --bundle-root BUNDLE_ROOT --output-root
                                  OUTPUT_ROOT
                                  [--include-review-queue INCLUDE_REVIEW_QUEUE]
                                  [--max-chain-depth MAX_CHAIN_DEPTH]
                                  [--min-evidence-count MIN_EVIDENCE_COUNT]
                                  [--write-jsonl | --no-write-jsonl]
                                  [--write-csv | --no-write-csv] [--overwrite]
                                  [--max-display-entities MAX_DISPLAY_ENTITIES]
                                  [--max-display-triples MAX_DISPLAY_TRIPLES]
                                  [--max-display-chains MAX_DISPLAY_CHAINS]
                                  [--max-display-triples-per-case MAX_DISPLAY_TRIPLES_PER_CASE]
                                  [--max-display-chains-per-case MAX_DISPLAY_CHAINS_PER_CASE]

options:
  -h, --help            show this help message and exit
  --bundle-root BUNDLE_ROOT
  --output-root OUTPUT_ROOT
  --include-review-queue INCLUDE_REVIEW_QUEUE
  --max-chain-depth MAX_CHAIN_DEPTH
  --min-evidence-count MIN_EVIDENCE_COUNT
  --write-jsonl, --no-write-jsonl
  --write-csv, --no-write-csv
  --overwrite
  --max-display-entities MAX_DISPLAY_ENTITIES
  --max-display-triples MAX_DISPLAY_TRIPLES
  --max-display-chains MAX_DISPLAY_CHAINS
  --max-display-triples-per-case MAX_DISPLAY_TRIPLES_PER_CASE
  --max-display-chains-per-case MAX_DISPLAY_CHAINS_PER_CASE
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/system_b_build_clean_kg.py:8
parser.add_argument("--bundle-root", action="append", required=True)
# src/code_engine/cli/system_b_build_clean_kg.py:8
parser.add_argument("--output-root", required=True)
# src/code_engine/cli/system_b_build_clean_kg.py:9
parser.add_argument("--include-review-queue")
# src/code_engine/cli/system_b_build_clean_kg.py:9
parser.add_argument("--max-chain-depth", type=int, default=3)
# src/code_engine/cli/system_b_build_clean_kg.py:9
parser.add_argument("--min-evidence-count", type=int, default=1)
# src/code_engine/cli/system_b_build_clean_kg.py:10
parser.add_argument("--write-jsonl", action=argparse.BooleanOptionalAction, default=True)
# src/code_engine/cli/system_b_build_clean_kg.py:10
parser.add_argument("--write-csv", action=argparse.BooleanOptionalAction, default=True)
# src/code_engine/cli/system_b_build_clean_kg.py:10
parser.add_argument("--overwrite", action="store_true")
# src/code_engine/cli/system_b_build_clean_kg.py:11
parser.add_argument("--max-display-entities", type=int, default=500)
# src/code_engine/cli/system_b_build_clean_kg.py:11
parser.add_argument("--max-display-triples", type=int, default=500)
# src/code_engine/cli/system_b_build_clean_kg.py:11
parser.add_argument("--max-display-chains", type=int, default=1500)
# src/code_engine/cli/system_b_build_clean_kg.py:11
parser.add_argument("--max-display-triples-per-case", type=int, default=150)
# src/code_engine/cli/system_b_build_clean_kg.py:11
parser.add_argument("--max-display-chains-per-case", type=int, default=300)
```

### `system_b_build_kg`

- **Command**：`python -m code_engine.cli.system_b_build_kg`
- **Purpose**：从 bundle 构建展示 KG。
- **Required arguments**：`parser.add_argument('--bundle-root',required=True)`；`parser.add_argument('--output-root',required=True)`
- **Optional arguments**：无独立可确认选项或由委托入口处理。
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/system_b_build_kg.py](../src/code_engine/cli/system_b_build_kg.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.system_b_build_kg --help`，exit 0；业务未执行。
- **Execution side effects**：写文件式导入/展示 KG/review queue，不等于已写正式 DB 或已分配审核。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: system_b_build_kg.py [-h] --bundle-root BUNDLE_ROOT --output-root
                            OUTPUT_ROOT

options:
  -h, --help            show this help message and exit
  --bundle-root BUNDLE_ROOT
  --output-root OUTPUT_ROOT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/system_b_build_kg.py:7
parser.add_argument('--bundle-root',required=True)
# src/code_engine/cli/system_b_build_kg.py:7
parser.add_argument('--output-root',required=True)
```

### `system_b_evaluation_export_paper`

- **Command**：`python -m code_engine.cli.system_b_evaluation_export_paper`
- **Purpose**：从 DB 导出评估论文材料。
- **Required arguments**：`parser.add_argument("--project-id", required=True)`；`parser.add_argument("--metric-run-id", required=True)`
- **Optional arguments**：`parser.add_argument("--database-url")`；`parser.add_argument("--output-root", default="system_b_outputs/evaluation")`；`parser.add_argument("--actor-user-id")`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/system_b_evaluation_export_paper.py](../src/code_engine/cli/system_b_evaluation_export_paper.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.system_b_evaluation_export_paper --help`，exit 1；业务未执行。
- **Execution side effects**：读取 DB/project/Gold 生成导出文件；不产生新的科学 Gold。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/system_b_evaluation_export_paper.py", line 9, in <module>
    from sqlalchemy import select
ModuleNotFoundError: No module named 'sqlalchemy'
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/system_b_evaluation_export_paper.py:93
parser.add_argument("--database-url")
# src/code_engine/cli/system_b_evaluation_export_paper.py:94
parser.add_argument("--output-root", default="system_b_outputs/evaluation")
# src/code_engine/cli/system_b_evaluation_export_paper.py:95
parser.add_argument("--project-id", required=True)
# src/code_engine/cli/system_b_evaluation_export_paper.py:96
parser.add_argument("--metric-run-id", required=True)
# src/code_engine/cli/system_b_evaluation_export_paper.py:97
parser.add_argument("--actor-user-id")
```

### `system_b_generate_review_queue`

- **Command**：`python -m code_engine.cli.system_b_generate_review_queue`
- **Purpose**：生成文件级 review queue。
- **Required arguments**：`parser.add_argument("--bundle-root", action="append", required=True)`；`parser.add_argument("--output-root", required=True)`
- **Optional arguments**：`parser.add_argument("--top-reviewable-per-case", type=int, default=20)`；`parser.add_argument("--random-fulltext-claims-per-case", type=int, default=30)`；`parser.add_argument("--low-priority-context-per-case", type=int, default=10)`；`parser.add_argument("--include-all-weak-candidates", action=argparse.BooleanOptionalAction, default=True)`；`parser.add_argument("--include-all-non-comparable-pairs", action=argparse.BooleanOptionalAction, default=True)`；`parser.add_argument("--include-formal-hypotheses", action=argparse.BooleanOptionalAction, default=True)`；`parser.add_argument("--seed", type=int, default=42)`；`parser.add_argument("--write-csv", action=argparse.BooleanOptionalAction, default=True)`；`parser.add_argument("--write-jsonl", action=argparse.BooleanOptionalAction, default=True)`；`parser.add_argument("--overwrite", action="store_true")`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/system_b_generate_review_queue.py](../src/code_engine/cli/system_b_generate_review_queue.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.system_b_generate_review_queue --help`，exit 0；业务未执行。
- **Execution side effects**：写文件式导入/展示 KG/review queue，不等于已写正式 DB 或已分配审核。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: system_b_generate_review_queue.py [-h] --bundle-root BUNDLE_ROOT
                                         --output-root OUTPUT_ROOT
                                         [--top-reviewable-per-case TOP_REVIEWABLE_PER_CASE]
                                         [--random-fulltext-claims-per-case RANDOM_FULLTEXT_CLAIMS_PER_CASE]
                                         [--low-priority-context-per-case LOW_PRIORITY_CONTEXT_PER_CASE]
                                         [--include-all-weak-candidates | --no-include-all-weak-candidates]
                                         [--include-all-non-comparable-pairs | --no-include-all-non-comparable-pairs]
                                         [--include-formal-hypotheses | --no-include-formal-hypotheses]
                                         [--seed SEED]
                                         [--write-csv | --no-write-csv]
                                         [--write-jsonl | --no-write-jsonl]
                                         [--overwrite]

options:
  -h, --help            show this help message and exit
  --bundle-root BUNDLE_ROOT
  --output-root OUTPUT_ROOT
  --top-reviewable-per-case TOP_REVIEWABLE_PER_CASE
  --random-fulltext-claims-per-case RANDOM_FULLTEXT_CLAIMS_PER_CASE
  --low-priority-context-per-case LOW_PRIORITY_CONTEXT_PER_CASE
  --include-all-weak-candidates, --no-include-all-weak-candidates
  --include-all-non-comparable-pairs, --no-include-all-non-comparable-pairs
  --include-formal-hypotheses, --no-include-formal-hypotheses
  --seed SEED
  --write-csv, --no-write-csv
  --write-jsonl, --no-write-jsonl
  --overwrite
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/system_b_generate_review_queue.py:11
parser.add_argument("--bundle-root", action="append", required=True)
# src/code_engine/cli/system_b_generate_review_queue.py:12
parser.add_argument("--output-root", required=True)
# src/code_engine/cli/system_b_generate_review_queue.py:13
parser.add_argument("--top-reviewable-per-case", type=int, default=20)
# src/code_engine/cli/system_b_generate_review_queue.py:14
parser.add_argument("--random-fulltext-claims-per-case", type=int, default=30)
# src/code_engine/cli/system_b_generate_review_queue.py:15
parser.add_argument("--low-priority-context-per-case", type=int, default=10)
# src/code_engine/cli/system_b_generate_review_queue.py:16
parser.add_argument("--include-all-weak-candidates", action=argparse.BooleanOptionalAction, default=True)
# src/code_engine/cli/system_b_generate_review_queue.py:17
parser.add_argument("--include-all-non-comparable-pairs", action=argparse.BooleanOptionalAction, default=True)
# src/code_engine/cli/system_b_generate_review_queue.py:18
parser.add_argument("--include-formal-hypotheses", action=argparse.BooleanOptionalAction, default=True)
# src/code_engine/cli/system_b_generate_review_queue.py:19
parser.add_argument("--seed", type=int, default=42)
# src/code_engine/cli/system_b_generate_review_queue.py:20
parser.add_argument("--write-csv", action=argparse.BooleanOptionalAction, default=True)
# src/code_engine/cli/system_b_generate_review_queue.py:21
parser.add_argument("--write-jsonl", action=argparse.BooleanOptionalAction, default=True)
# src/code_engine/cli/system_b_generate_review_queue.py:22
parser.add_argument("--overwrite", action="store_true")
```

### `system_b_import_evaluation_staging`

- **Command**：`python -m code_engine.cli.system_b_import_evaluation_staging`
- **Purpose**：预览/导入 staging 为 DB review items；不分配。
- **Required arguments**：`p.add_argument("--staging-root",type=Path,required=True)`；`p.add_argument("--project-id",required=True)`
- **Optional arguments**：`p.add_argument("--database-url")`；`p.add_argument("--split",default="unspecified")`；`p.add_argument("--sampling-plan",default="all")`；`p.add_argument("--apply",action="store_true")`；`p.add_argument("--allow-production",action="store_true")`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/system_b_import_evaluation_staging.py](../src/code_engine/cli/system_b_import_evaluation_staging.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.system_b_import_evaluation_staging --help`，exit 1；业务未执行。
- **Execution side effects**：默认 preview 访问目标 DB；--apply 写 ReviewItem/audit，assignments_created=0；production 需额外许可。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/system_b_import_evaluation_staging.py", line 5, in <module>
    from sqlalchemy import select
ModuleNotFoundError: No module named 'sqlalchemy'
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/system_b_import_evaluation_staging.py:18
p.add_argument("--staging-root",type=Path,required=True)
# src/code_engine/cli/system_b_import_evaluation_staging.py:18
p.add_argument("--project-id",required=True)
# src/code_engine/cli/system_b_import_evaluation_staging.py:18
p.add_argument("--database-url")
# src/code_engine/cli/system_b_import_evaluation_staging.py:18
p.add_argument("--split",default="unspecified")
# src/code_engine/cli/system_b_import_evaluation_staging.py:18
p.add_argument("--sampling-plan",default="all")
# src/code_engine/cli/system_b_import_evaluation_staging.py:18
p.add_argument("--apply",action="store_true")
# src/code_engine/cli/system_b_import_evaluation_staging.py:18
p.add_argument("--allow-production",action="store_true")
```

### `system_b_ingest`

- **Command**：`python -m code_engine.cli.system_b_ingest`
- **Purpose**：单 bundle 文件级导入。
- **Required arguments**：`parser.add_argument("--case-bundle", required=True)`；`parser.add_argument("--output-root", required=True)`
- **Optional arguments**：`parser.add_argument("--case-label")`
- **Relevant environment variables**：`NCBI_TOOL`、`NCBI_EMAIL`、`NCBI_API_KEY`、`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/system_b_ingest.py](../src/code_engine/cli/system_b_ingest.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.system_b_ingest --help`，exit 0；业务未执行。
- **Execution side effects**：写文件式导入/展示 KG/review queue，不等于已写正式 DB 或已分配审核。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: system_b_ingest.py [-h] --case-bundle CASE_BUNDLE --output-root
                          OUTPUT_ROOT [--case-label CASE_LABEL]

Ingest an exported case bundle into System B

options:
  -h, --help            show this help message and exit
  --case-bundle CASE_BUNDLE
  --output-root OUTPUT_ROOT
  --case-label CASE_LABEL
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/system_b_ingest.py:22
parser.add_argument("--case-bundle", required=True)
# src/code_engine/cli/system_b_ingest.py:23
parser.add_argument("--output-root", required=True)
# src/code_engine/cli/system_b_ingest.py:24
parser.add_argument("--case-label")
```

### `system_b_ingest_batch`

- **Command**：`python -m code_engine.cli.system_b_ingest_batch`
- **Purpose**：批量 bundle 文件级导入。
- **Required arguments**：`parser.add_argument("--bundle-root", required=True)`；`parser.add_argument("--output-root", required=True)`；`parser.add_argument("--registry", required=True)`
- **Optional arguments**：`parser.add_argument("--include-preserved")`；`parser.add_argument("--case-glob", default="*")`；`parser.add_argument("--overwrite", action="store_true")`；`parser.add_argument("--strict", action="store_true")`；`parser.add_argument("--write-markdown", action="store_true")`；`parser.add_argument("--write-csv", action="store_true")`
- **Relevant environment variables**：`NCBI_TOOL`、`NCBI_EMAIL`、`NCBI_API_KEY`、`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/system_b_ingest_batch.py](../src/code_engine/cli/system_b_ingest_batch.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.system_b_ingest_batch --help`，exit 0；业务未执行。
- **Execution side effects**：写文件式导入/展示 KG/review queue，不等于已写正式 DB 或已分配审核。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: system_b_ingest_batch.py [-h] --bundle-root BUNDLE_ROOT --output-root
                                OUTPUT_ROOT --registry REGISTRY
                                [--include-preserved INCLUDE_PRESERVED]
                                [--case-glob CASE_GLOB] [--overwrite]
                                [--strict] [--write-markdown] [--write-csv]

Ingest multiple exported case bundles into System B

options:
  -h, --help            show this help message and exit
  --bundle-root BUNDLE_ROOT
  --output-root OUTPUT_ROOT
  --registry REGISTRY
  --include-preserved INCLUDE_PRESERVED
  --case-glob CASE_GLOB
  --overwrite
  --strict
  --write-markdown
  --write-csv
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/system_b_ingest_batch.py:12
parser.add_argument("--bundle-root", required=True)
# src/code_engine/cli/system_b_ingest_batch.py:13
parser.add_argument("--output-root", required=True)
# src/code_engine/cli/system_b_ingest_batch.py:14
parser.add_argument("--registry", required=True)
# src/code_engine/cli/system_b_ingest_batch.py:15
parser.add_argument("--include-preserved")
# src/code_engine/cli/system_b_ingest_batch.py:16
parser.add_argument("--case-glob", default="*")
# src/code_engine/cli/system_b_ingest_batch.py:17
parser.add_argument("--overwrite", action="store_true")
# src/code_engine/cli/system_b_ingest_batch.py:18
parser.add_argument("--strict", action="store_true")
# src/code_engine/cli/system_b_ingest_batch.py:19
parser.add_argument("--write-markdown", action="store_true")
# src/code_engine/cli/system_b_ingest_batch.py:20
parser.add_argument("--write-csv", action="store_true")
```

### `system_b_query_kg`

- **Command**：`python -m code_engine.cli.system_b_query_kg`
- **Purpose**：查询展示 KG。
- **Required arguments**：`p.add_argument('--kg-root',required=True)`
- **Optional arguments**：`p.add_argument('--entity')`；`p.add_argument('--depth',type=int,default=1)`；`p.add_argument('--triple')`；`p.add_argument('--subject')`；`p.add_argument('--predicate')`；`p.add_argument('--object')`；`p.add_argument('--path-from')`；`p.add_argument('--path-to')`；`p.add_argument('--max-depth',type=int,default=3)`；`p.add_argument('--case-id')`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/system_b_query_kg.py](../src/code_engine/cli/system_b_query_kg.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.system_b_query_kg --help`，exit 0；业务未执行。
- **Execution side effects**：读取本地 KG 并输出查询结果。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: system_b_query_kg.py [-h] --kg-root KG_ROOT [--entity ENTITY]
                            [--depth DEPTH] [--triple TRIPLE]
                            [--subject SUBJECT] [--predicate PREDICATE]
                            [--object OBJECT] [--path-from PATH_FROM]
                            [--path-to PATH_TO] [--max-depth MAX_DEPTH]
                            [--case-id CASE_ID]

options:
  -h, --help            show this help message and exit
  --kg-root KG_ROOT
  --entity ENTITY
  --depth DEPTH
  --triple TRIPLE
  --subject SUBJECT
  --predicate PREDICATE
  --object OBJECT
  --path-from PATH_FROM
  --path-to PATH_TO
  --max-depth MAX_DEPTH
  --case-id CASE_ID
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/system_b_query_kg.py:6
p.add_argument('--kg-root',required=True)
# src/code_engine/cli/system_b_query_kg.py:6
p.add_argument('--entity')
# src/code_engine/cli/system_b_query_kg.py:6
p.add_argument('--depth',type=int,default=1)
# src/code_engine/cli/system_b_query_kg.py:6
p.add_argument('--triple')
# src/code_engine/cli/system_b_query_kg.py:6
p.add_argument('--subject')
# src/code_engine/cli/system_b_query_kg.py:6
p.add_argument('--predicate')
# src/code_engine/cli/system_b_query_kg.py:6
p.add_argument('--object')
# src/code_engine/cli/system_b_query_kg.py:6
p.add_argument('--path-from')
# src/code_engine/cli/system_b_query_kg.py:6
p.add_argument('--path-to')
# src/code_engine/cli/system_b_query_kg.py:6
p.add_argument('--max-depth',type=int,default=3)
# src/code_engine/cli/system_b_query_kg.py:6
p.add_argument('--case-id')
```

### `system_b_serve_dashboard`

- **Command**：`python -m code_engine.cli.system_b_serve_dashboard`
- **Purpose**：启动文件级 dashboard 服务。
- **Required arguments**：`p.add_argument('--system-b-root',required=True)`；`p.add_argument('--kg-root',required=True)`
- **Optional arguments**：`p.add_argument('--host',default='127.0.0.1')`；`p.add_argument('--port',type=int,default=8765)`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/system_b_serve_dashboard.py](../src/code_engine/cli/system_b_serve_dashboard.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.system_b_serve_dashboard --help`，exit 0；业务未执行。
- **Execution side effects**：启动本地展示服务/监听端口；不是认证评审服务。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: system_b_serve_dashboard.py [-h] --system-b-root SYSTEM_B_ROOT
                                   --kg-root KG_ROOT [--host HOST]
                                   [--port PORT]

options:
  -h, --help            show this help message and exit
  --system-b-root SYSTEM_B_ROOT
  --kg-root KG_ROOT
  --host HOST
  --port PORT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/system_b_serve_dashboard.py:6
p.add_argument('--system-b-root',required=True)
# src/code_engine/cli/system_b_serve_dashboard.py:6
p.add_argument('--kg-root',required=True)
# src/code_engine/cli/system_b_serve_dashboard.py:6
p.add_argument('--host',default='127.0.0.1')
# src/code_engine/cli/system_b_serve_dashboard.py:6
p.add_argument('--port',type=int,default=8765)
```

### `system_b_serve_kg`

- **Command**：`python -m code_engine.cli.system_b_serve_kg`
- **Purpose**：启动 KG 展示服务。
- **Required arguments**：`p.add_argument('--kg-root',required=True)`
- **Optional arguments**：`p.add_argument('--host',default='127.0.0.1')`；`p.add_argument('--port',type=int,default=8765)`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/system_b_serve_kg.py](../src/code_engine/cli/system_b_serve_kg.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.system_b_serve_kg --help`，exit 0；业务未执行。
- **Execution side effects**：启动本地展示服务/监听端口；不是认证评审服务。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: system_b_serve_kg.py [-h] --kg-root KG_ROOT [--host HOST] [--port PORT]

options:
  -h, --help         show this help message and exit
  --kg-root KG_ROOT
  --host HOST
  --port PORT
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/system_b_serve_kg.py:6
p.add_argument('--kg-root',required=True)
# src/code_engine/cli/system_b_serve_kg.py:6
p.add_argument('--host',default='127.0.0.1')
# src/code_engine/cli/system_b_serve_kg.py:6
p.add_argument('--port',type=int,default=8765)
```

### `system_b_serve_knowledge_explorer`

- **Command**：`python -m code_engine.cli.system_b_serve_knowledge_explorer`
- **Purpose**：启动 Flask Atlas 认证/评审服务。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`p.add_argument("--display-kg-root")`；`p.add_argument("--projection-registry")`；`p.add_argument("--review-root")`；`p.add_argument("--host",default="127.0.0.1")`；`p.add_argument("--port",type=int,default=8765)`；`auth.add_argument("--require-auth",dest="require_auth",action="store_true")`；`auth.add_argument("--no-auth",dest="require_auth",action="store_false")`；`p.add_argument("--users-file")`；`p.add_argument("--public-preview",action="store_true")`；`p.add_argument("--allow-registration",action="store_true")`；`p.add_argument("--auth-lockout-seconds",type=int,default=300)`；`p.add_argument("--auth-max-failed-attempts",type=int,default=5)`；`p.add_argument("--database-url")`；`p.add_argument("--require-database",action="store_true")`；`p.add_argument("--legacy-json-readonly",action="store_true")`
- **Relevant environment variables**：`ATLAS_SECRET_KEY`、`ATLAS_DATABASE_URL`。本模块直接读取：ATLAS_SECRET_KEY。
- **Source file**：[src/code_engine/cli/system_b_serve_knowledge_explorer.py](../src/code_engine/cli/system_b_serve_knowledge_explorer.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.system_b_serve_knowledge_explorer --help`，exit 1；业务未执行。
- **Execution side effects**：Flask 监听端口；登录/评审/账号请求可写 DB 或 legacy 用户/评审文件。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/system_b_serve_knowledge_explorer.py", line 3, in <module>
    from code_engine.system_b.explorer.explorer_server import serve
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/explorer/explorer_server.py", line 14, in <module>
    from code_engine.system_b.persistence.database import ATLAS_SCHEMA_HEAD, create_atlas_engine, database_url as resolve_database_url, session_factory, session_scope, sqlite_health
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/persistence/database.py", line 10, in <module>
    from sqlalchemy import create_engine, event, text
ModuleNotFoundError: No module named 'sqlalchemy'
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
p.add_argument("--display-kg-root")
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
p.add_argument("--projection-registry")
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
p.add_argument("--review-root")
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
p.add_argument("--host",default="127.0.0.1")
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
p.add_argument("--port",type=int,default=8765)
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
auth.add_argument("--require-auth",dest="require_auth",action="store_true")
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
auth.add_argument("--no-auth",dest="require_auth",action="store_false")
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
p.add_argument("--users-file")
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
p.add_argument("--public-preview",action="store_true")
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
p.add_argument("--allow-registration",action="store_true")
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
p.add_argument("--auth-lockout-seconds",type=int,default=300)
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
p.add_argument("--auth-max-failed-attempts",type=int,default=5)
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
p.add_argument("--database-url")
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
p.add_argument("--require-database",action="store_true")
# src/code_engine/cli/system_b_serve_knowledge_explorer.py:5
p.add_argument("--legacy-json-readonly",action="store_true")
```

### `system_b_sync_system_a`

- **Command**：`python -m code_engine.cli.system_b_sync_system_a`
- **Purpose**：校验 handoff 后同步 Atlas，包括 active registry 更新。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`parser.add_argument("--runs-root",type=Path,default=Path("runs"))`；`parser.add_argument("--database-url")`；`parser.add_argument("--output-root",type=Path,default=Path("system_b_outputs/system_a_sync"))`；`parser.add_argument("--once",action="store_true",default=True)`；`parser.add_argument("--dry-run",action="store_true")`；`parser.add_argument("--manifest",type=Path)`；`parser.add_argument("--batch-id")`；`parser.add_argument("--adapter-version",default=ADAPTER_VERSION)`；`parser.add_argument("--quarantine-root",type=Path)`；`parser.add_argument("--no-database-write",action="store_true")`；`parser.add_argument("--refresh-current-projection",action=argparse.BooleanOptionalAction,default=True)`
- **Relevant environment variables**：`ATLAS_DATABASE_URL`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/system_b_sync_system_a.py](../src/code_engine/cli/system_b_sync_system_a.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.system_b_sync_system_a --help`，exit 1；业务未执行。
- **Execution side effects**：同步 projection，非 dry-run 可更新 per-case/current active registry 和 DB；--no-database-write 不等于不 activation。
- **Availability status**：**PARTIAL**。

本轮阻断：

```text
Traceback (most recent call last):
  File "<frozen runpy>", line 198, in _run_module_as_main
  File "<frozen runpy>", line 88, in _run_code
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/cli/system_b_sync_system_a.py", line 5, in <module>
    from code_engine.system_b.adapters import ADAPTER_VERSION
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/adapters/__init__.py", line 3, in <module>
    from .abstract_l2_projection import ADAPTER_VERSION as ABSTRACT_L2_ADAPTER_VERSION, AbstractL2ProjectionAdapter
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/adapters/abstract_l2_projection.py", line 11, in <module>
    from code_engine.integration.atlas_handoff import canonical_json, resolve_artifact
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/__init__.py", line 4, in <module>
    from .atlas_publish import publish_completed_scientific_run
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/atlas_publish.py", line 20, in <module>
    from code_engine.system_b.system_a_sync import sync_system_a
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/system_a_sync.py", line 13, in <module>
    from sqlalchemy import select
ModuleNotFoundError: No module named 'sqlalchemy'
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/system_b_sync_system_a.py:10
parser.add_argument("--runs-root",type=Path,default=Path("runs"))
# src/code_engine/cli/system_b_sync_system_a.py:10
parser.add_argument("--database-url")
# src/code_engine/cli/system_b_sync_system_a.py:10
parser.add_argument("--output-root",type=Path,default=Path("system_b_outputs/system_a_sync"))
# src/code_engine/cli/system_b_sync_system_a.py:10
parser.add_argument("--once",action="store_true",default=True)
# src/code_engine/cli/system_b_sync_system_a.py:10
parser.add_argument("--dry-run",action="store_true")
# src/code_engine/cli/system_b_sync_system_a.py:10
parser.add_argument("--manifest",type=Path)
# src/code_engine/cli/system_b_sync_system_a.py:10
parser.add_argument("--batch-id")
# src/code_engine/cli/system_b_sync_system_a.py:10
parser.add_argument("--adapter-version",default=ADAPTER_VERSION)
# src/code_engine/cli/system_b_sync_system_a.py:10
parser.add_argument("--quarantine-root",type=Path)
# src/code_engine/cli/system_b_sync_system_a.py:10
parser.add_argument("--no-database-write",action="store_true")
# src/code_engine/cli/system_b_sync_system_a.py:10
parser.add_argument("--refresh-current-projection",action=argparse.BooleanOptionalAction,default=True)
```

### `triple_batch`

- **Command**：`python -m code_engine.cli.triple_batch`
- **Purpose**：按 triples 批量执行并可 resume。
- **Required arguments**：`parser.add_argument("--triples", type=Path, required=True, help="JSONL seed triples")`；`parser.add_argument("--batch-dir", type=Path, required=True)`
- **Optional arguments**：`parser.add_argument("--batch-id")`；`parser.add_argument("--resume", action="store_true")`；`mode.add_argument("--execute", action="store_true")`；`mode.add_argument("--dry-run", action="store_true")`；`api.add_argument("--api", action="store_true")`；`api.add_argument("--no-api", action="store_true")`；`network.add_argument("--network", action="store_true")`；`network.add_argument("--no-network", action="store_true")`；`parser.add_argument("--l1-mode", choices=("abstract_screening", "progressive_fulltext"), default="abstract_screening")`；`parser.add_argument("--enable-fulltext-escalation", action="store_true")`；`parser.add_argument("--enable-conflict-timeline", action="store_true", default=True)`；`parser.add_argument("--enable-evidence-graph", action="store_true", default=True)`；`parser.add_argument("--pilot-profile", choices=("ketamine",))`；`parser.add_argument("--l1-provider", choices=("deepseek",))`；`parser.add_argument("--l1-model")`；`parser.add_argument("--max-papers", type=int)`；`parser.add_argument("--until", choices=STEP_ORDER, default="report")`；`parser.add_argument("--allow-uncertain-intake", action="store_true")`；`cache.add_argument("--enable-paper-artifact-cache", action="store_true", default=True)`；`cache.add_argument("--no-cross-batch-paper-cache", action="store_true")`；`parser.add_argument("--paper-artifact-cache-index", type=Path, default=DEFAULT_PAPER_ARTIFACT_CACHE_INDEX)`
- **Relevant environment variables**：`L1_PROVIDER`、`MODEL_NAME`、`DEEPSEEK_API_KEY`、`L1_CONNECT_TIMEOUT_SECONDS`、`L1_READ_TIMEOUT_SECONDS`、`L1_MAX_RETRIES`。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/triple_batch.py](../src/code_engine/cli/triple_batch.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.triple_batch --help`，exit 0；业务未执行。
- **Execution side effects**：写 run/state/artifacts/reports/cache/bundle；execute/api/network 可检索、下载及付费；部分路径可触发发布，不能将 dry-run 当无文件写入。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: triple_batch.py [-h] --triples TRIPLES --batch-dir BATCH_DIR
                       [--batch-id BATCH_ID] [--resume]
                       [--execute | --dry-run] [--api | --no-api]
                       [--network | --no-network]
                       [--l1-mode {abstract_screening,progressive_fulltext}]
                       [--enable-fulltext-escalation]
                       [--enable-conflict-timeline] [--enable-evidence-graph]
                       [--pilot-profile {ketamine}] [--l1-provider {deepseek}]
                       [--l1-model L1_MODEL] [--max-papers MAX_PAPERS]
                       [--until {intake,search,acquisition,payload,abstract_l1,l2_abstract,evidence_graph_core,abstract_conflict_screening,fulltext_escalation,fulltext_availability,fulltext_acquisition,fulltext_l1,l2_fulltext,fulltext_conflict_confirmation,l1,l1_5,l2,mechanism,conflict,hypothesis,conflict_timeline,evidence_graph,validation,report}]
                       [--allow-uncertain-intake]
                       [--enable-paper-artifact-cache | --no-cross-batch-paper-cache]
                       [--paper-artifact-cache-index PAPER_ARTIFACT_CACHE_INDEX]

Run a dry-run/no-network triple-first batch

options:
  -h, --help            show this help message and exit
  --triples TRIPLES     JSONL seed triples
  --batch-dir BATCH_DIR
  --batch-id BATCH_ID
  --resume
  --execute
  --dry-run
  --api
  --no-api
  --network
  --no-network
  --l1-mode {abstract_screening,progressive_fulltext}
  --enable-fulltext-escalation
  --enable-conflict-timeline
  --enable-evidence-graph
  --pilot-profile {ketamine}
  --l1-provider {deepseek}
  --l1-model L1_MODEL
  --max-papers MAX_PAPERS
  --until {intake,search,acquisition,payload,abstract_l1,l2_abstract,evidence_graph_core,abstract_conflict_screening,fulltext_escalation,fulltext_availability,fulltext_acquisition,fulltext_l1,l2_fulltext,fulltext_conflict_confirmation,l1,l1_5,l2,mechanism,conflict,hypothesis,conflict_timeline,evidence_graph,validation,report}
  --allow-uncertain-intake
  --enable-paper-artifact-cache
  --no-cross-batch-paper-cache
  --paper-artifact-cache-index PAPER_ARTIFACT_CACHE_INDEX
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/triple_batch.py:17
parser.add_argument("--triples", type=Path, required=True, help="JSONL seed triples")
# src/code_engine/cli/triple_batch.py:18
parser.add_argument("--batch-dir", type=Path, required=True)
# src/code_engine/cli/triple_batch.py:19
parser.add_argument("--batch-id")
# src/code_engine/cli/triple_batch.py:20
parser.add_argument("--resume", action="store_true")
# src/code_engine/cli/triple_batch.py:22
mode.add_argument("--execute", action="store_true")
# src/code_engine/cli/triple_batch.py:23
mode.add_argument("--dry-run", action="store_true")
# src/code_engine/cli/triple_batch.py:25
api.add_argument("--api", action="store_true")
# src/code_engine/cli/triple_batch.py:26
api.add_argument("--no-api", action="store_true")
# src/code_engine/cli/triple_batch.py:28
network.add_argument("--network", action="store_true")
# src/code_engine/cli/triple_batch.py:29
network.add_argument("--no-network", action="store_true")
# src/code_engine/cli/triple_batch.py:30
parser.add_argument("--l1-mode", choices=("abstract_screening", "progressive_fulltext"), default="abstract_screening")
# src/code_engine/cli/triple_batch.py:31
parser.add_argument("--enable-fulltext-escalation", action="store_true")
# src/code_engine/cli/triple_batch.py:32
parser.add_argument("--enable-conflict-timeline", action="store_true", default=True)
# src/code_engine/cli/triple_batch.py:33
parser.add_argument("--enable-evidence-graph", action="store_true", default=True)
# src/code_engine/cli/triple_batch.py:34
parser.add_argument("--pilot-profile", choices=("ketamine",))
# src/code_engine/cli/triple_batch.py:35
parser.add_argument("--l1-provider", choices=("deepseek",))
# src/code_engine/cli/triple_batch.py:36
parser.add_argument("--l1-model")
# src/code_engine/cli/triple_batch.py:37
parser.add_argument("--max-papers", type=int)
# src/code_engine/cli/triple_batch.py:38
parser.add_argument("--until", choices=STEP_ORDER, default="report")
# src/code_engine/cli/triple_batch.py:39
parser.add_argument("--allow-uncertain-intake", action="store_true")
# src/code_engine/cli/triple_batch.py:41
cache.add_argument("--enable-paper-artifact-cache", action="store_true", default=True)
# src/code_engine/cli/triple_batch.py:42
cache.add_argument("--no-cross-batch-paper-cache", action="store_true")
# src/code_engine/cli/triple_batch.py:43
parser.add_argument("--paper-artifact-cache-index", type=Path, default=DEFAULT_PAPER_ARTIFACT_CACHE_INDEX)
```

### `validate`

- **Command**：`python -m code_engine.cli.validate`
- **Purpose**：配置/schema/输入验证；不代表科学结论验证。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`parser.add_argument("--config")`；`parser.add_argument("--config-type", choices=("l2_l3_ontology_rules", "context_axis_map", "domain_spec", "validation_plan", "entity_registry"))`；`parser.add_argument("--manifest", action="store_true")`；`parser.add_argument("--payloads", action="store_true")`；`parser.add_argument("--strict", action="store_true")`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/validate.py](../src/code_engine/cli/validate.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.validate --help`，exit 0；业务未执行。
- **Execution side effects**：检查本地配置/索引/输入；具体报告写入由参数指定。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: validate.py [-h] [--config CONFIG]
                   [--config-type {l2_l3_ontology_rules,context_axis_map,domain_spec,validation_plan,entity_registry}]
                   [--manifest] [--payloads] [--strict]

Run local C.O.D.E. validation audits. Manifest and payload audits are legacy
compatibility operations.

options:
  -h, --help            show this help message and exit
  --config CONFIG
  --config-type {l2_l3_ontology_rules,context_axis_map,domain_spec,validation_plan,entity_registry}
  --manifest
  --payloads
  --strict
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/validate.py:16
parser.add_argument("--config")
# src/code_engine/cli/validate.py:17
parser.add_argument("--config-type", choices=("l2_l3_ontology_rules", "context_axis_map", "domain_spec", "validation_plan", "entity_registry"))
# src/code_engine/cli/validate.py:18
parser.add_argument("--manifest", action="store_true")
# src/code_engine/cli/validate.py:19
parser.add_argument("--payloads", action="store_true")
# src/code_engine/cli/validate.py:20
parser.add_argument("--strict", action="store_true")
```

### `validate_hypothesis`

- **Command**：`python -m code_engine.cli.validate_hypothesis`
- **Purpose**：调用验证服务检查候选假设。
- **Required arguments**：`parser.add_argument("--hypothesis-file", required=True)`
- **Optional arguments**：`parser.add_argument("--domain", default="general_biomedical")`；`parser.add_argument("--relation-type", default="unknown")`；`parser.add_argument("--dry-run", action="store_true", default=True)`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/validate_hypothesis.py](../src/code_engine/cli/validate_hypothesis.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.validate_hypothesis --help`，exit 0；业务未执行。
- **Execution side effects**：按配置使用本地索引/cache/验证器并输出结果，远程模式可联网。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: validate_hypothesis.py [-h] --hypothesis-file HYPOTHESIS_FILE
                              [--domain DOMAIN]
                              [--relation-type RELATION_TYPE] [--dry-run]

options:
  -h, --help            show this help message and exit
  --hypothesis-file HYPOTHESIS_FILE
  --domain DOMAIN
  --relation-type RELATION_TYPE
  --dry-run
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/validate_hypothesis.py:14
parser.add_argument("--hypothesis-file", required=True)
# src/code_engine/cli/validate_hypothesis.py:15
parser.add_argument("--domain", default="general_biomedical")
# src/code_engine/cli/validate_hypothesis.py:16
parser.add_argument("--relation-type", default="unknown")
# src/code_engine/cli/validate_hypothesis.py:17
parser.add_argument("--dry-run", action="store_true", default=True)
```

### `validation_preflight`

- **Command**：`python -m code_engine.cli.validation_preflight`
- **Purpose**：本地验证索引 readiness。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：`parser.add_argument("--validation-index-dir")`；`parser.add_argument("--validation-cache-dir")`；`parser.add_argument("--output-dir", default=".")`；`parser.add_argument("--json", action="store_true")`
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/validation_preflight.py](../src/code_engine/cli/validation_preflight.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.validation_preflight --help`，exit 0；业务未执行。
- **Execution side effects**：检查本地配置/索引/输入；具体报告写入由参数指定。
- **Availability status**：**AVAILABLE_AND_VERIFIED**。

本轮 help 实际输出：

```text
usage: validation_preflight.py [-h]
                               [--validation-index-dir VALIDATION_INDEX_DIR]
                               [--validation-cache-dir VALIDATION_CACHE_DIR]
                               [--output-dir OUTPUT_DIR] [--json]

Audit external validation indexes and policy without executing queries

options:
  -h, --help            show this help message and exit
  --validation-index-dir VALIDATION_INDEX_DIR
  --validation-cache-dir VALIDATION_CACHE_DIR
  --output-dir OUTPUT_DIR
  --json
```

参数源码（含 default/type/choices；子命令的 required 不等于所有模式同时必填）：

```python
# src/code_engine/cli/validation_preflight.py:12
parser.add_argument("--validation-index-dir")
# src/code_engine/cli/validation_preflight.py:13
parser.add_argument("--validation-cache-dir")
# src/code_engine/cli/validation_preflight.py:14
parser.add_argument("--output-dir", default=".")
# src/code_engine/cli/validation_preflight.py:15
parser.add_argument("--json", action="store_true")
```

### `visualize`

- **Command**：`python -m code_engine.cli.visualize`
- **Purpose**：可视化 MVP 占位，未实现。
- **Required arguments**：parser 未声明全局必填；仍可能要求子命令/互斥输入或有效业务输入，见下方注册片段。
- **Optional arguments**：无独立可确认选项或由委托入口处理。
- **Relevant environment variables**：未发现本模块直接读取的专用环境变量；通用 PYTHONPATH 按需。本模块直接读取：未发现固定名称。
- **Source file**：[src/code_engine/cli/visualize.py](../src/code_engine/cli/visualize.py)；main/parse_args 与调用链；下面保留实际参数注册行号。
- **Verification method**：`python -m code_engine.cli.visualize --help`，exit 0；业务未执行。
- **Execution side effects**：只打印未实现提示；没有可视化执行能力。
- **Availability status**：**NOT_IMPLEMENTED**。

本轮 help 实际输出：

```text
Visualization MVP is not implemented; graph JSON contracts are available.
```

## 4. 包内其他 python -m 模块

这些入口不属于 cli/，其中多个为旧 benchmark/离线 staging 专用，不能据其存在宣称完整科研产品可用。

### `src/agents/context_axis_agent.py`

- **Command**：`python -m agents.context_axis_agent`
- **Purpose**：Aggregate mined context mentions into a generated axis map.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/agents/context_axis_agent.py](../src/agents/context_axis_agent.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_NOT_EXECUTED。

```python
# line 31
parser.add_argument("--input", default=INPUT_PATH)
# line 32
parser.add_argument("--output", default=OUTPUT_PATH)
```

### `src/agents/domain_bootstrap_agent.py`

- **Command**：`python -m agents.domain_bootstrap_agent`
- **Purpose**：Domain bootstrap agent.

This deterministic template agent writes a domain_spec config. It does not make
scientific truth claims and can run without an API key.
- **Required arguments**：`parser.add_argument("topic", help="Explicit domain topic; no default pilot is selected")`
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/agents/domain_bootstrap_agent.py](../src/agents/domain_bootstrap_agent.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_NOT_EXECUTED。

```python
# line 34
parser.add_argument("topic", help="Explicit domain topic; no default pilot is selected")
# line 35
parser.add_argument("--output", default=OUTPUT_PATH)
```

### `src/agents/hypothesis_critic_agent.py`

- **Command**：`python -m agents.hypothesis_critic_agent`
- **Purpose**：Critic agent that reports risks without changing scores.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/agents/hypothesis_critic_agent.py](../src/agents/hypothesis_critic_agent.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_NOT_EXECUTED。

```python
# line 42
parser.add_argument("--input", default=INPUT_PATH)
# line 43
parser.add_argument("--output", default=OUTPUT_PATH)
```

### `src/agents/validation_planner_agent.py`

- **Command**：`python -m agents.validation_planner_agent`
- **Purpose**：Generate a validation plan from candidate hypotheses using deterministic rules.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/agents/validation_planner_agent.py](../src/agents/validation_planner_agent.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_NOT_EXECUTED。

```python
# line 42
parser.add_argument("--input", default=INPUT_PATH)
# line 43
parser.add_argument("--output", default=OUTPUT_PATH)
```

### `src/code_engine/context_attribution/conflict_adjudication/offline_orchestration.py`

- **Command**：`python -m code_engine.context_attribution.conflict_adjudication.offline_orchestration`
- **Purpose**：Zero-API materialization of the conflict-adjudication orchestration.
- **Required arguments**：`parser.add_argument("--output", required=True)`；`parser.add_argument("--layer-split-run", required=True)`；`parser.add_argument("--raw-candidates", required=True)`；`parser.add_argument("--target-pair-id", required=True)`；`parser.add_argument("--baseline-git-head", required=True)`
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/context_attribution/conflict_adjudication/offline_orchestration.py](../src/code_engine/context_attribution/conflict_adjudication/offline_orchestration.py)
- **Verification method**：`--help` exit 0，业务未执行。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_AND_VERIFIED。

```python
# line 682
parser.add_argument("--output", required=True)
# line 683
parser.add_argument("--layer-split-run", required=True)
# line 684
parser.add_argument("--raw-candidates", required=True)
# line 685
parser.add_argument("--target-pair-id", required=True)
# line 686
parser.add_argument("--baseline-git-head", required=True)
# line 687
parser.add_argument("--additional-source", action="append", default=[])
```

```text
usage: offline_orchestration.py [-h] --output OUTPUT --layer-split-run
                                LAYER_SPLIT_RUN --raw-candidates
                                RAW_CANDIDATES --target-pair-id TARGET_PAIR_ID
                                --baseline-git-head BASELINE_GIT_HEAD
                                [--additional-source ADDITIONAL_SOURCE]

options:
  -h, --help            show this help message and exit
  --output OUTPUT
  --layer-split-run LAYER_SPLIT_RUN
  --raw-candidates RAW_CANDIDATES
  --target-pair-id TARGET_PAIR_ID
  --baseline-git-head BASELINE_GIT_HEAD
  --additional-source ADDITIONAL_SOURCE
```

### `src/code_engine/context_attribution/offline_alignment_v2.py`

- **Command**：`python -m code_engine.context_attribution.offline_alignment_v2`
- **Purpose**：Zero-provider, read-only migration replay for claim-alignment taxonomy v2.
- **Required arguments**：`parser.add_argument("--output", required=True, type=Path)`；`parser.add_argument("--previous-run", required=True, type=Path)`；`parser.add_argument("--raw-candidates", required=True, type=Path)`；`parser.add_argument("--role-config", required=True, type=Path)`；`parser.add_argument("--bridge-policy", required=True, type=Path)`
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/context_attribution/offline_alignment_v2.py](../src/code_engine/context_attribution/offline_alignment_v2.py)
- **Verification method**：`--help` exit 0，业务未执行。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_AND_VERIFIED。

```python
# line 373
parser.add_argument("--output", required=True, type=Path)
# line 374
parser.add_argument("--previous-run", required=True, type=Path)
# line 375
parser.add_argument("--raw-candidates", required=True, type=Path)
# line 376
parser.add_argument("--role-config", required=True, type=Path)
# line 377
parser.add_argument("--bridge-policy", required=True, type=Path)
```

```text
usage: offline_alignment_v2.py [-h] --output OUTPUT --previous-run
                               PREVIOUS_RUN --raw-candidates RAW_CANDIDATES
                               --role-config ROLE_CONFIG --bridge-policy
                               BRIDGE_POLICY

options:
  -h, --help            show this help message and exit
  --output OUTPUT
  --previous-run PREVIOUS_RUN
  --raw-candidates RAW_CANDIDATES
  --role-config ROLE_CONFIG
  --bridge-policy BRIDGE_POLICY
```

### `src/code_engine/context_attribution/offline_candidate_qualification.py`

- **Command**：`python -m code_engine.context_attribution.offline_candidate_qualification`
- **Purpose**：Materialize the L3c candidate-qualification sidecars without external effects.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/context_attribution/offline_candidate_qualification.py](../src/code_engine/context_attribution/offline_candidate_qualification.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：PARTIAL。 无可用的通用 --help 契约；不是推荐用户入口。

### `src/code_engine/context_attribution/offline_context_remediation.py`

- **Command**：`python -m code_engine.context_attribution.offline_context_remediation`
- **Purpose**：Observation-scoped remediation registry replay with no execution authority.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/context_attribution/offline_context_remediation.py](../src/code_engine/context_attribution/offline_context_remediation.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：PARTIAL。 无可用的通用 --help 契约；不是推荐用户入口。

### `src/code_engine/context_attribution/offline_l4_entry_gate.py`

- **Command**：`python -m code_engine.context_attribution.offline_l4_entry_gate`
- **Purpose**：Zero-provider replay for L4 Context Readiness and Difference Authority.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/context_attribution/offline_l4_entry_gate.py](../src/code_engine/context_attribution/offline_l4_entry_gate.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：PARTIAL。 无可用的通用 --help 契约；不是推荐用户入口。

### `src/code_engine/context_attribution/offline_split.py`

- **Command**：`python -m code_engine.context_attribution.offline_split`
- **Purpose**：Zero-provider architecture-split materializer.

This module only reads explicitly supplied local artifacts.  It imports no
Provider client, does not inspect environment variables, and has no network or
download capability.
- **Required arguments**：`parser.add_argument("--output", required=True)`；`parser.add_argument("--candidates", required=True)`；`parser.add_argument("--observations", required=True)`；`parser.add_argument("--observation-validation-audit", required=True)`；`parser.add_argument("--legacy-provider-calls", required=True)`；`parser.add_argument("--registry", required=True)`；`parser.add_argument("--composition", required=True)`；`parser.add_argument("--target-pair-id", required=True)`
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/context_attribution/offline_split.py](../src/code_engine/context_attribution/offline_split.py)
- **Verification method**：`--help` exit 0，业务未执行。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_AND_VERIFIED。

```python
# line 517
parser.add_argument("--output", required=True)
# line 518
parser.add_argument("--candidates", required=True)
# line 519
parser.add_argument("--observations", required=True)
# line 520
parser.add_argument("--observation-validation-audit", required=True)
# line 521
parser.add_argument("--legacy-provider-calls", required=True)
# line 522
parser.add_argument("--registry", required=True)
# line 523
parser.add_argument("--composition", required=True)
# line 524
parser.add_argument("--target-pair-id", required=True)
```

```text
usage: offline_split.py [-h] --output OUTPUT --candidates CANDIDATES
                        --observations OBSERVATIONS
                        --observation-validation-audit
                        OBSERVATION_VALIDATION_AUDIT --legacy-provider-calls
                        LEGACY_PROVIDER_CALLS --registry REGISTRY
                        --composition COMPOSITION --target-pair-id
                        TARGET_PAIR_ID

options:
  -h, --help            show this help message and exit
  --output OUTPUT
  --candidates CANDIDATES
  --observations OBSERVATIONS
  --observation-validation-audit OBSERVATION_VALIDATION_AUDIT
  --legacy-provider-calls LEGACY_PROVIDER_CALLS
  --registry REGISTRY
  --composition COMPOSITION
  --target-pair-id TARGET_PAIR_ID
```

### `src/code_engine/evaluation/historical_replay.py`

- **Command**：`python -m code_engine.evaluation.historical_replay`
- **Purpose**：Historical replay benchmark skeleton.

The MVP partitions cached payloads by paper year when available and performs
lightweight entity/context mention checks against future-corpus text.
- **Required arguments**：`parser.add_argument("--cutoff-year", type=int, required=True)`；`parser.add_argument("--future-start", type=int, required=True)`；`parser.add_argument("--future-end", type=int, required=True)`
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/evaluation/historical_replay.py](../src/code_engine/evaluation/historical_replay.py)
- **Verification method**：`--help` exit 0，业务未执行。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_AND_VERIFIED。

```python
# line 108
parser.add_argument("--cutoff-year", type=int, required=True)
# line 109
parser.add_argument("--future-start", type=int, required=True)
# line 110
parser.add_argument("--future-end", type=int, required=True)
```

```text
usage: historical_replay.py [-h] --cutoff-year CUTOFF_YEAR --future-start
                            FUTURE_START --future-end FUTURE_END

Run historical replay benchmark skeleton.

options:
  -h, --help            show this help message and exit
  --cutoff-year CUTOFF_YEAR
  --future-start FUTURE_START
  --future-end FUTURE_END
```

### `src/code_engine/graph/context_mining.py`

- **Command**：`python -m code_engine.graph.context_mining`
- **Purpose**：Rule-based context mining for C.O.D.E. v4.0.

This layer converts L1.5 refined tuples into span-grounded ContextMention
records. It is deterministic and rejects spans that cannot be located in the
source evidence sentence.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/graph/context_mining.py](../src/code_engine/graph/context_mining.py)
- **Verification method**：`--help` exit 0，业务未执行。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_AND_VERIFIED。

```python
# line 177
parser.add_argument("--input-dir", default=L1_5_INPUT_DIR)
# line 178
parser.add_argument("--axis-map", default=CONTEXT_AXIS_MAP_PATH)
```

```text
usage: context_mining.py [-h] [--input-dir INPUT_DIR] [--axis-map AXIS_MAP]

Mine span-grounded context mentions from L1.5 refined tuples.

options:
  -h, --help            show this help message and exit
  --input-dir INPUT_DIR
  --axis-map AXIS_MAP
```

### `src/code_engine/query/cli.py`

- **Command**：`python -m code_engine.query.cli`
- **Purpose**：Command-line interface for offline query coverage and delta planning.
- **Required arguments**：`parser.add_argument("--query", required=True)`
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/query/cli.py](../src/code_engine/query/cli.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_NOT_EXECUTED。

```python
# line 24
parser.add_argument("--query", required=True)
# line 25
parser.add_argument("--mode", choices=("parse", "coverage", "plan", "answer", "intent", "search-plan", "l1-plan", "intake", "update"), default="answer")
# line 26
parser.add_argument("--dry-run", action="store_true", help="Retained explicitly for update planning.")
# line 27
parser.add_argument("--no-api", action="store_true", help="Explicitly document offline execution.")
# line 28
parser.add_argument("--max-new-papers", type=int)
# line 29
parser.add_argument("--max-api-calls", type=int)
# line 30
parser.add_argument("--max-chunks", type=int)
# line 31
parser.add_argument("--max-tokens", type=int)
# line 32
parser.add_argument("--candidate-papers", help="Optional fixture/mock candidate-paper JSON list; no search is executed.")
# line 33
parser.add_argument("--repository-root", default=".")
# line 34
parser.add_argument(
        "--legacy-source",
        help="Explicit archived repository root; never selected automatically.",
    )
```

### `src/code_engine/tools/audit_core_observations.py`

- **Command**：`python -m code_engine.tools.audit_core_observations`
- **Purpose**：Print a strict core-canonical observation audit for one run.
- **Required arguments**：`parser.add_argument("--run", type=Path, required=True)`
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/tools/audit_core_observations.py](../src/code_engine/tools/audit_core_observations.py)
- **Verification method**：`--help` exit 0，业务未执行。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_AND_VERIFIED。

```python
# line 22
parser.add_argument("--run", type=Path, required=True)
```

```text
usage: audit_core_observations.py [-h] --run RUN

options:
  -h, --help  show this help message and exit
  --run RUN
```

### `src/code_engine/tools/build_lincs_l1000_index.py`

- **Command**：`python -m code_engine.tools.build_lincs_l1000_index`
- **Purpose**：历史兼容/固定阶段入口；以 main 分支为准
- **Required arguments**：`parser.add_argument("--dataset",required=True)`；`parser.add_argument("--data-root",type=Path,required=True)`；`parser.add_argument("--manifest",type=Path,required=True)`；`parser.add_argument("--perturbagen",required=True)`
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/tools/build_lincs_l1000_index.py](../src/code_engine/tools/build_lincs_l1000_index.py)
- **Verification method**：`--help` exit 0，业务未执行。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_AND_VERIFIED。

```python
# line 11
parser.add_argument("--dataset",required=True)
# line 11
parser.add_argument("--data-root",type=Path,required=True)
# line 11
parser.add_argument("--manifest",type=Path,required=True)
# line 12
parser.add_argument("--perturbagen",required=True)
# line 12
parser.add_argument("--context")
# line 12
parser.add_argument("--landmark-only",action="store_true")
# line 12
parser.add_argument("--top-k-genes",type=int,default=50)
```

```text
usage: build_lincs_l1000_index.py [-h] --dataset DATASET --data-root DATA_ROOT
                                  --manifest MANIFEST --perturbagen
                                  PERTURBAGEN [--context CONTEXT]
                                  [--landmark-only]
                                  [--top-k-genes TOP_K_GENES]

options:
  -h, --help            show this help message and exit
  --dataset DATASET
  --data-root DATA_ROOT
  --manifest MANIFEST
  --perturbagen PERTURBAGEN
  --context CONTEXT
  --landmark-only
  --top-k-genes TOP_K_GENES
```

### `src/code_engine/tools/cleanup_case_runs.py`

- **Command**：`python -m code_engine.tools.cleanup_case_runs`
- **Purpose**：Safely archive case-specific run directories without deleting data.
- **Required arguments**：`parser.add_argument("--case-slug",required=True)`
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/tools/cleanup_case_runs.py](../src/code_engine/tools/cleanup_case_runs.py)
- **Verification method**：`--help` exit 0，业务未执行。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_AND_VERIFIED。

```python
# line 43
parser.add_argument("--case-slug",required=True)
# line 43
parser.add_argument("--archive-root",default="runs_archive")
# line 44
parser.add_argument("--preserve-run",action="append",default=[])
# line 44
parser.add_argument("--preserve-audit",action="append",default=[])
# line 45
mode.add_argument("--dry-run",action="store_true")
# line 45
mode.add_argument("--apply",action="store_true")
```

```text
usage: cleanup_case_runs.py [-h] --case-slug CASE_SLUG
                            [--archive-root ARCHIVE_ROOT]
                            [--preserve-run PRESERVE_RUN]
                            [--preserve-audit PRESERVE_AUDIT]
                            [--dry-run | --apply]

options:
  -h, --help            show this help message and exit
  --case-slug CASE_SLUG
  --archive-root ARCHIVE_ROOT
  --preserve-run PRESERVE_RUN
  --preserve-audit PRESERVE_AUDIT
  --dry-run
  --apply
```

### `src/code_engine/tools/prepare_lincs_l1000.py`

- **Command**：`python -m code_engine.tools.prepare_lincs_l1000`
- **Purpose**：历史兼容/固定阶段入口；以 main 分支为准
- **Required arguments**：`parser.add_argument("--dataset",required=True)`；`parser.add_argument("--data-root",type=Path,required=True)`；`parser.add_argument("--manifest",type=Path,required=True)`
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/tools/prepare_lincs_l1000.py](../src/code_engine/tools/prepare_lincs_l1000.py)
- **Verification method**：`--help` exit 0，业务未执行。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_AND_VERIFIED。

```python
# line 11
parser.add_argument("--dataset",required=True)
# line 11
parser.add_argument("--data-root",type=Path,required=True)
# line 12
parser.add_argument("--manifest",type=Path,required=True)
# line 12
parser.add_argument("--check",action="store_true")
# line 12
parser.add_argument("--unpack",action="store_true")
```

```text
usage: prepare_lincs_l1000.py [-h] --dataset DATASET --data-root DATA_ROOT
                              --manifest MANIFEST [--check] [--unpack]

options:
  -h, --help            show this help message and exit
  --dataset DATASET
  --data-root DATA_ROOT
  --manifest MANIFEST
  --check
  --unpack
```

### `src/code_engine/visualization/cli.py`

- **Command**：`python -m code_engine.visualization.cli`
- **Purpose**：Compatibility entrypoint for the package visualization CLI.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/code_engine/visualization/cli.py](../src/code_engine/visualization/cli.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：PARTIAL。 无可用的通用 --help 契约；不是推荐用户入口。

### `src/evaluation/historical_replay.py`

- **Command**：`python -m evaluation.historical_replay`
- **Purpose**：Legacy evaluation and CLI wrapper.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/evaluation/historical_replay.py](../src/evaluation/historical_replay.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：PARTIAL。 无可用的通用 --help 契约；不是推荐用户入口。

### `src/pipelines/context_mining.py`

- **Command**：`python -m pipelines.context_mining`
- **Purpose**：Legacy graph and CLI wrapper; prefer :mod:`code_engine.graph.context_mining`.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/pipelines/context_mining.py](../src/pipelines/context_mining.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：PARTIAL。 无可用的通用 --help 契约；不是推荐用户入口。

### `src/pipelines/manifest_validation.py`

- **Command**：`python -m pipelines.manifest_validation`
- **Purpose**：Audit validators for global_manifest.json and Stage1 weighted payloads.

These validators are intentionally non-invasive: by default they write audit
reports without blocking legacy Stage0/Stage1 flows. Passing --strict raises on
critical errors after writing the audit artifacts.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/pipelines/manifest_validation.py](../src/pipelines/manifest_validation.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_NOT_EXECUTED。

```python
# line 204
parser.add_argument("--manifest", default=GLOBAL_MANIFEST_PATH)
# line 205
parser.add_argument("--payload-dir", default=PAYLOAD_DIR)
# line 206
parser.add_argument("--strict", action="store_true")
```

### `src/pipelines/stage2_l1_extract.py`

- **Command**：`python -m pipelines.stage2_l1_extract`
- **Purpose**：Legacy Stage2 path forwarding to the offline L1 v2 CLI.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/pipelines/stage2_l1_extract.py](../src/pipelines/stage2_l1_extract.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：PARTIAL。 无可用的通用 --help 契约；不是推荐用户入口。

### `src/pipelines/stage3_l1_5_refiner.py`

- **Command**：`python -m pipelines.stage3_l1_5_refiner`
- **Purpose**：Legacy Stage3 path for deterministic legacy/L1-v2 refinement.
- **Required arguments**：`parser.add_argument("--input", required=True)`；`parser.add_argument("--output", required=True)`
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/pipelines/stage3_l1_5_refiner.py](../src/pipelines/stage3_l1_5_refiner.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_NOT_EXECUTED。

```python
# line 10
parser.add_argument("--input", required=True)
# line 11
parser.add_argument("--output", required=True)
```

### `src/pipelines/stage5_shannon_matrix.py`

- **Command**：`python -m pipelines.stage5_shannon_matrix`
- **Purpose**：C.O.D.E. v4.0 Stage 5 Orchestrator: L2 Ontology Alignment + L3 Conflict Discovery.

The legacy CLI entrypoint is preserved, but deterministic work is delegated to
ontology_alignment, conflict_discovery, and context_attribution modules.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/pipelines/stage5_shannon_matrix.py](../src/pipelines/stage5_shannon_matrix.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：AVAILABLE_NOT_EXECUTED。

```python
# line 184
parser.add_argument("--config-path", default=DEFAULT_CONFIG_PATH)
# line 185
parser.add_argument("--allow-fallback", action="store_true", help="Allow demo fallback config and write audit.")
# line 186
parser.add_argument("--strict-config", action="store_true", default=True, help="Fail if required config is missing.")
# line 187
parser.add_argument("--no-strict-config", dest="strict_config", action="store_false")
# line 189
resolver_group.add_argument(
        "--resolver-cascade",
        dest="resolver_cascade",
        action="store_true",
        default=True,
        help="Use the type/relation-aware resolver cascade (default).",
    )
# line 196
resolver_group.add_argument(
        "--legacy-synonym-only",
        action="store_true",
        help="Explicitly use the legacy synonym-map/uppercase normalizer.",
    )
# line 201
parser.add_argument(
        "--include-low-confidence",
        action="store_true",
        help="Include unresolved/ambiguous observations in conflict statistics.",
    )
# line 206
parser.add_argument("--entity-registry-path", default=None, help="Explicit curated anchor fixture/path; no registry is loaded by default.")
```

### `src/pipelines/stage6_l4_beam_search.py`

- **Command**：`python -m pipelines.stage6_l4_beam_search`
- **Purpose**：C.O.D.E. Core Pipeline - Stage 6: Layer 4 Bounded Regularized Hypothesis Optimization Engine
Universal Release 6.7.0 (Production Core - Global Consistency & Causal Tax Edition)

[Release 6.7.0 Features]:
- L5 loss integration: enforces an omics‑guided consistency premium inside the loss function.
- True subgraph bootstrap: operates 100‑pass resampling over PyG neighbor edges to estimate confidence intervals.
- Dynamic ablation summary: computes ratios across all parallel contra‑state machines.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/pipelines/stage6_l4_beam_search.py](../src/pipelines/stage6_l4_beam_search.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：PARTIAL。 无可用的通用 --help 契约；不是推荐用户入口。

### `src/pipelines/stage7_l5_falsification.py`

- **Command**：`python -m pipelines.stage7_l5_falsification`
- **Purpose**：C.O.D.E. v4.0 Stage 7: External Validation Orchestrator.

This replaces pass-by-fallback behavior with explicit validator coverage states.
The curated omics validator is intentionally named as curated/demo coverage, not
full LINCS validation.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/pipelines/stage7_l5_falsification.py](../src/pipelines/stage7_l5_falsification.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：PARTIAL。 无可用的通用 --help 契约；不是推荐用户入口。

### `src/query/cli.py`

- **Command**：`python -m query.cli`
- **Purpose**：Legacy CLI wrapper; prefer ``python -m code_engine.cli.query``.
- **Required arguments**：没有通用参数契约；固定输入或委托入口
- **Optional arguments**：见下方精确注册片段。
- **Relevant environment variables**：本模块直接读取 未发现固定名称；通用 PYTHONPATH；跨阶段 provider 配置按手册。
- **Source file**：[src/query/cli.py](../src/query/cli.py)
- **Verification method**：仅静态读取，未执行；无 argparse 的入口未尝试 --help，防止直接执行 main。
- **Execution side effects**：业务可能写报告/阶段产物；cleanup 可移动/清理数据，LINCS prepare 可解包，旧 pipelines 可固定路径读写或付费；不能仅凭 offline/名称假定无副作用。
- **Availability status**：PARTIAL。 无可用的通用 --help 契约；不是推荐用户入口。

## 5. scripts/ 与 tools/ 实际入口（全量静态登记）

本附录收录有 __main__ 标记的脚本。很多绑定历史 run、冻结 manifest、固定问题/审查范围，不是正式通用 CLI。除明确记录的 tools --help 外均未执行，尤其无 parser 的脚本禁止假设 --help 安全。以下源参数都是实际注册片段；不是建议直接运行历史实验。每条均要求该脚本硬编码/manifest 指定输入真实存在，历史授权不得移用到新 case。

### `scripts/archive_search_plan_v24_alpha314e_final_completion.py`

- **Command**：`python scripts/archive_search_plan_v24_alpha314e_final_completion.py`
- **Purpose**：Fail-closed archival export of the already-completed alpha3.14e review.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/archive_search_plan_v24_alpha314e_final_completion.py](../scripts/archive_search_plan_v24_alpha314e_final_completion.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/audit_entity_normalization.py`

- **Command**：`python scripts/audit_entity_normalization.py`
- **Purpose**：Build a detailed audit for entity normalization decisions.
- **Required arguments**：`parser.add_argument("--run-dir", required=True)`
- **Optional arguments**：`parser.add_argument("--output")`；`parser.add_argument("--top-n", type=int, default=25)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/audit_entity_normalization.py](../scripts/audit_entity_normalization.py)；参数行号 116、117、118
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/audit_three_state_entity_adjudication.py`

- **Command**：`python scripts/audit_three_state_entity_adjudication.py`
- **Purpose**：Offline transition audit for evidence-aware three-state adjudication.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/audit_three_state_entity_adjudication.py](../scripts/audit_three_state_entity_adjudication.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/build_extraction_asset_preservation_v1.py`

- **Command**：`python scripts/build_extraction_asset_preservation_v1.py`
- **Purpose**：Build the HIF1A extraction preservation audit entirely from local artifacts.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/build_extraction_asset_preservation_v1.py](../scripts/build_extraction_asset_preservation_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/build_historical_extraction_lineage_forensics_v1.py`

- **Command**：`python scripts/build_historical_extraction_lineage_forensics_v1.py`
- **Purpose**：Build the HIF1A historical-lineage forensic audit using local files only.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/build_historical_extraction_lineage_forensics_v1.py](../scripts/build_historical_extraction_lineage_forensics_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/build_lincs_index.py`

- **Command**：`python scripts/build_lincs_index.py`
- **Purpose**：C.O.D.E. Tooling Script - Curated/Demo Omics Registry Builder
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 CODE_OMICS_TARGETS；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/build_lincs_index.py](../scripts/build_lincs_index.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/execute_search_plan_v24_alpha322_log_namespace_validation_offline.py`

- **Command**：`python scripts/execute_search_plan_v24_alpha322_log_namespace_validation_offline.py`
- **Purpose**：Artifact-only orchestration around the two-line versioned namespace fix.
- **Required arguments**：`parser.add_argument("phase", choices=("preflight", "release"))`
- **Optional arguments**：`parser.add_argument("--preflight-root")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/execute_search_plan_v24_alpha322_log_namespace_validation_offline.py](../scripts/execute_search_plan_v24_alpha322_log_namespace_validation_offline.py)；参数行号 325、326
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/finalize_search_plan_v24_alpha313_harmonized_review.py`

- **Command**：`python scripts/finalize_search_plan_v24_alpha313_harmonized_review.py`
- **Purpose**：Unblind and compute frozen alpha3.13 metrics only after both passes are sealed.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/finalize_search_plan_v24_alpha313_harmonized_review.py](../scripts/finalize_search_plan_v24_alpha313_harmonized_review.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/finalize_search_plan_v24_alpha314b_harmonized_review.py`

- **Command**：`python scripts/finalize_search_plan_v24_alpha314b_harmonized_review.py`
- **Purpose**：Freeze alpha3.14b blinded results, then unblind and apply frozen metrics.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/finalize_search_plan_v24_alpha314b_harmonized_review.py](../scripts/finalize_search_plan_v24_alpha314b_harmonized_review.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/finalize_search_plan_v24_alpha314e_harmonized_review.py`

- **Command**：`python scripts/finalize_search_plan_v24_alpha314e_harmonized_review.py`
- **Purpose**：Freeze all blinded review outputs before any arm map or metric access.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/finalize_search_plan_v24_alpha314e_harmonized_review.py](../scripts/finalize_search_plan_v24_alpha314e_harmonized_review.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/freeze_search_plan_v24_alpha322_oracle_v2_preflight_failure_offline.py`

- **Command**：`python scripts/freeze_search_plan_v24_alpha322_oracle_v2_preflight_failure_offline.py`
- **Purpose**：Preserve the stopped release preflight; never repair or restart its driver.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/freeze_search_plan_v24_alpha322_oracle_v2_preflight_failure_offline.py](../scripts/freeze_search_plan_v24_alpha322_oracle_v2_preflight_failure_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/freeze_search_plan_v24_alpha322dr_failed_evidence_offline.py`

- **Command**：`python scripts/freeze_search_plan_v24_alpha322dr_failed_evidence_offline.py`
- **Purpose**：Packaging-only seal of the stopped D-R attempt. No scenario/fixture reruns.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/freeze_search_plan_v24_alpha322dr_failed_evidence_offline.py](../scripts/freeze_search_plan_v24_alpha322dr_failed_evidence_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/freeze_search_plan_v24_alpha322r11_verified_audit_offline.py`

- **Command**：`python scripts/freeze_search_plan_v24_alpha322r11_verified_audit_offline.py`
- **Purpose**：Finish the evidence-only R1.1 audit with a narrowly corrected audit guard.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/freeze_search_plan_v24_alpha322r11_verified_audit_offline.py](../scripts/freeze_search_plan_v24_alpha322r11_verified_audit_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/freeze_search_plan_v24_alpha322r1_failed_evidence_offline.py`

- **Command**：`python scripts/freeze_search_plan_v24_alpha322r1_failed_evidence_offline.py`
- **Purpose**：Packaging-only seal of the failed R1 run; NO fixture/code repair or rerun.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/freeze_search_plan_v24_alpha322r1_failed_evidence_offline.py](../scripts/freeze_search_plan_v24_alpha322r1_failed_evidence_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/maintenance/cleanup_legacy_artifacts.py`

- **Command**：`python scripts/maintenance/cleanup_legacy_artifacts.py`
- **Purpose**：Inventory and clean regenerable runtime artifacts.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`mode.add_argument("--dry-run", action="store_true", help="inventory only (default)")`；`mode.add_argument("--apply", action="store_true", help="apply known-safe cleanup")`；`parser.add_argument("--quarantine", action="store_true", help="with --apply, isolate uncertain legacy artifacts")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/maintenance/cleanup_legacy_artifacts.py](../scripts/maintenance/cleanup_legacy_artifacts.py)；参数行号 207、208、209
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_canonical_source_identity_context_requirement_pi3k_v1.py`

- **Command**：`python scripts/run_canonical_source_identity_context_requirement_pi3k_v1.py`
- **Purpose**：Build canonical source identity, context requirement, and frozen PI3K v2 artifacts.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_canonical_source_identity_context_requirement_pi3k_v1.py](../scripts/run_canonical_source_identity_context_requirement_pi3k_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_code_blind_evidence_review_three_pilot_propositions_offline.py`

- **Command**：`python scripts/run_code_blind_evidence_review_three_pilot_propositions_offline.py`
- **Purpose**：Prepare three blinded, source-grounded human review packets offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_code_blind_evidence_review_three_pilot_propositions_offline.py](../scripts/run_code_blind_evidence_review_three_pilot_propositions_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_code_builder_to_conflict_integration_offline.py`

- **Command**：`python scripts/run_code_builder_to_conflict_integration_offline.py`
- **Purpose**：Real SEEN-data bridge acceptance; no requests, discovery, or inference.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_code_builder_to_conflict_integration_offline.py](../scripts/run_code_builder_to_conflict_integration_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_code_first_pilot_bound_builder_v4_development_execution.py`

- **Command**：`python scripts/run_code_first_pilot_bound_builder_v4_development_execution.py`
- **Purpose**：Execute the one frozen pilot-bound Builder V4 development request.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_code_first_pilot_bound_builder_v4_development_execution.py](../scripts/run_code_first_pilot_bound_builder_v4_development_execution.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_code_pilot_bound_builder_v4_request_freeze_offline.py`

- **Command**：`python scripts/run_code_pilot_bound_builder_v4_request_freeze_offline.py`
- **Purpose**：Freeze one pilot-bound Builder V4 request without executing it.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_code_pilot_bound_builder_v4_request_freeze_offline.py](../scripts/run_code_pilot_bound_builder_v4_request_freeze_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_code_pilot_bound_quality_v2_development_execution.py`

- **Command**：`python scripts/run_code_pilot_bound_quality_v2_development_execution.py`
- **Purpose**：Execute exactly one frozen pilot-bound Quality V2 development request.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--preflight-only", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_code_pilot_bound_quality_v2_development_execution.py](../scripts/run_code_pilot_bound_quality_v2_development_execution.py)；参数行号 713
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_code_pilot_bound_quality_v2_request_freeze_offline.py`

- **Command**：`python scripts/run_code_pilot_bound_quality_v2_request_freeze_offline.py`
- **Purpose**：Freeze one Quality V2 request for the authentic pilot Builder V4 output.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_code_pilot_bound_quality_v2_request_freeze_offline.py](../scripts/run_code_pilot_bound_quality_v2_request_freeze_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_code_post_pilot_handoff_to_construction_adapter_offline.py`

- **Command**：`python scripts/run_code_post_pilot_handoff_to_construction_adapter_offline.py`
- **Purpose**：Run the bounded offline handoff-to-construction adapter acceptance.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_code_post_pilot_handoff_to_construction_adapter_offline.py](../scripts/run_code_post_pilot_handoff_to_construction_adapter_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_code_seen_full_pipeline_development_offline.py`

- **Command**：`python scripts/run_code_seen_full_pipeline_development_offline.py`
- **Purpose**：Bounded replay of authentic SEEN Builder V4 inputs; never dispatch a request.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_code_seen_full_pipeline_development_offline.py](../scripts/run_code_seen_full_pipeline_development_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_context_readiness_signal_bridge_forensics_v1.py`

- **Command**：`python scripts/run_context_readiness_signal_bridge_forensics_v1.py`
- **Purpose**：Build candidate-only Context readiness v3 and PI3K bridge forensics offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_context_readiness_signal_bridge_forensics_v1.py](../scripts/run_context_readiness_signal_bridge_forensics_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_core_linkage_human_annotation_pilot_packaging_v1.py`

- **Command**：`python scripts/run_core_linkage_human_annotation_pilot_packaging_v1.py`
- **Purpose**：Build the offline Core Linkage human-annotation pilot package v1.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--output", type=Path, default=OUT_RUN, help="Reserved for compatibility; canonical output is fixed.")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_core_linkage_human_annotation_pilot_packaging_v1.py](../scripts/run_core_linkage_human_annotation_pilot_packaging_v1.py)；参数行号 804
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_core_reference_adjudication_packaging_v1.py`

- **Command**：`python scripts/run_core_reference_adjudication_packaging_v1.py`
- **Purpose**：Package every current Core Linkage target for blind reference adjudication.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_core_reference_adjudication_packaging_v1.py](../scripts/run_core_reference_adjudication_packaging_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_entity_cleaner_integrity_repair_v1.py`

- **Command**：`python scripts/run_entity_cleaner_integrity_repair_v1.py`
- **Purpose**：Offline corpus replay for EntityCleanerBoundaryIntegrityV1.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--focused-pass-count", type=int, default=0)`；`parser.add_argument("--related-pass-count", type=int, default=0)`；`parser.add_argument("--full-pass-count", type=int, default=0)`；`parser.add_argument("--full-failure-id", action="append", default=[])`；`parser.add_argument("--compileall", default="not_run")`；`parser.add_argument("--git-diff-check", default="not_run")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_entity_cleaner_integrity_repair_v1.py](../scripts/run_entity_cleaner_integrity_repair_v1.py)；参数行号 868、869、870、871、872、873
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_entity_integrity_consumer_gate_pair_context_requirements_v1.py`

- **Command**：`python scripts/run_entity_integrity_consumer_gate_pair_context_requirements_v1.py`
- **Purpose**：Materialize the offline entity-gate and pair-requirement v1 audit package.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_entity_integrity_consumer_gate_pair_context_requirements_v1.py](../scripts/run_entity_integrity_consumer_gate_pair_context_requirements_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_experimental_context_gap_closure_v2_and_e2e_v1.py`

- **Command**：`python scripts/run_experimental_context_gap_closure_v2_and_e2e_v1.py`
- **Purpose**：Offline Context Gap Closure v2 and held-out single-case E2E replay.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_experimental_context_gap_closure_v2_and_e2e_v1.py](../scripts/run_experimental_context_gap_closure_v2_and_e2e_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_experimental_core_projection_comparative_linkage_repair_v1.py`

- **Command**：`python scripts/run_experimental_core_projection_comparative_linkage_repair_v1.py`
- **Purpose**：Build the immutable, zero-network experimental-core projection/link repair run.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_experimental_core_projection_comparative_linkage_repair_v1.py](../scripts/run_experimental_core_projection_comparative_linkage_repair_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_provenance_authority_pair_context_entity_integrity_pi3k_v1.py`

- **Command**：`python scripts/run_provenance_authority_pair_context_entity_integrity_pi3k_v1.py`
- **Purpose**：Build the Provenance/Pair Context/Entity Integrity frozen PI3K v3 audit.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_provenance_authority_pair_context_entity_integrity_pi3k_v1.py](../scripts/run_provenance_authority_pair_context_entity_integrity_pi3k_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_reference_guided_experimental_core_repair_v1.py`

- **Command**：`python scripts/run_reference_guided_experimental_core_repair_v1.py`
- **Purpose**：Offline evaluation replay for Experimental Core repair v1.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_reference_guided_experimental_core_repair_v1.py](../scripts/run_reference_guided_experimental_core_repair_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha313_harmonized_deepseek_review.py`

- **Command**：`python scripts/run_search_plan_v24_alpha313_harmonized_deepseek_review.py`
- **Purpose**：Execute only the frozen alpha3.13 arm-blinded DeepSeek review batches.
- **Required arguments**：`parser.add_argument("mode", choices=("prepare", "run", "seal-failure"))`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 DEEPSEEK_API_KEY；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha313_harmonized_deepseek_review.py](../scripts/run_search_plan_v24_alpha313_harmonized_deepseek_review.py)；参数行号 280
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha314b_harmonized_review_continuation.py`

- **Command**：`python scripts/run_search_plan_v24_alpha314b_harmonized_review_continuation.py`
- **Purpose**：Seven never-inferred PASS B DeepSeek batches under frozen identity binding V2.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 DEEPSEEK_API_KEY；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha314b_harmonized_review_continuation.py](../scripts/run_search_plan_v24_alpha314b_harmonized_review_continuation.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha314e_harmonized_review_continuation.py`

- **Command**：`python scripts/run_search_plan_v24_alpha314e_harmonized_review_continuation.py`
- **Purpose**：Sequential Pass B batch-3 replacement, then batches 4-8, under frozen V4.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 DEEPSEEK_API_KEY；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha314e_harmonized_review_continuation.py](../scripts/run_search_plan_v24_alpha314e_harmonized_review_continuation.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha318b2_builder_v3.py`

- **Command**：`python scripts/run_search_plan_v24_alpha318b2_builder_v3.py`
- **Purpose**：Execute the 28 frozen BODY-only V3 requests once, then freeze Quality inputs.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha318b2_builder_v3.py](../scripts/run_search_plan_v24_alpha318b2_builder_v3.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha318b_builder.py`

- **Command**：`python scripts/run_search_plan_v24_alpha318b_builder.py`
- **Purpose**：One-attempt-only runner for the 28 frozen alpha3.18B Builder requests.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 DEEPSEEK_API_KEY；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha318b_builder.py](../scripts/run_search_plan_v24_alpha318b_builder.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha318c_quality.py`

- **Command**：`python scripts/run_search_plan_v24_alpha318c_quality.py`
- **Purpose**：Execute the three frozen Quality V2 groups once under the Flash binding.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha318c_quality.py](../scripts/run_search_plan_v24_alpha318c_quality.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha319a2_full_six_frame_restart.py`

- **Command**：`python scripts/run_search_plan_v24_alpha319a2_full_six_frame_restart.py`
- **Purpose**：Run the authorized alpha3.19A2 PubMed frame-only technical restart.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha319a2_full_six_frame_restart.py](../scripts/run_search_plan_v24_alpha319a2_full_six_frame_restart.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha319a_ncbi_source_acquisition.py`

- **Command**：`python scripts/run_search_plan_v24_alpha319a_ncbi_source_acquisition.py`
- **Purpose**：Execute only the frozen alpha3.19A NCBI source and JATS acquisition.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha319a_ncbi_source_acquisition.py](../scripts/run_search_plan_v24_alpha319a_ncbi_source_acquisition.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha319b_dedup_seen_sampling_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha319b_dedup_seen_sampling_offline.py`
- **Purpose**：Offline alpha3.19B identity deduplication and frozen deterministic sampling.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha319b_dedup_seen_sampling_offline.py](../scripts/run_search_plan_v24_alpha319b_dedup_seen_sampling_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha319c_pubmed_metadata_eligibility.py`

- **Command**：`python scripts/run_search_plan_v24_alpha319c_pubmed_metadata_eligibility.py`
- **Purpose**：Execute frozen alpha3.19C PubMed-only metadata and pre-OA eligibility.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha319c_pubmed_metadata_eligibility.py](../scripts/run_search_plan_v24_alpha319c_pubmed_metadata_eligibility.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha319d1_updateof_resolution_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha319d1_updateof_resolution_offline.py`
- **Purpose**：Resolve the single alpha3.19D handoff UpdateOf state, offline and mechanically.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha319d1_updateof_resolution_offline.py](../scripts/run_search_plan_v24_alpha319d1_updateof_resolution_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha319d_pmc_oa_jats_construction_eligibility.py`

- **Command**：`python scripts/run_search_plan_v24_alpha319d_pmc_oa_jats_construction_eligibility.py`
- **Purpose**：Frozen alpha3.19D: PMC OA/JATS acquisition and mechanical eligibility only.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha319d_pmc_oa_jats_construction_eligibility.py](../scripts/run_search_plan_v24_alpha319d_pmc_oa_jats_construction_eligibility.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha319e1_source_token_authority_audit_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha319e1_source_token_authority_audit_offline.py`
- **Purpose**：Offline, append-only authority audit of frozen alpha3.19E Builder tokens.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha319e1_source_token_authority_audit_offline.py](../scripts/run_search_plan_v24_alpha319e1_source_token_authority_audit_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha319e_builder_request_freeze_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha319e_builder_request_freeze_offline.py`
- **Purpose**：Freeze alpha3.19E construction documents, BODY anchors, and Builder V3 requests.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha319e_builder_request_freeze_offline.py](../scripts/run_search_plan_v24_alpha319e_builder_request_freeze_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha319f1_zero_quality_input_gate_audit_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha319f1_zero_quality_input_gate_audit_offline.py`
- **Purpose**：Read-only structural replay of the frozen alpha3.19F deterministic gates.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha319f1_zero_quality_input_gate_audit_offline.py](../scripts/run_search_plan_v24_alpha319f1_zero_quality_input_gate_audit_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha319f_builder_v3_execution.py`

- **Command**：`python scripts/run_search_plan_v24_alpha319f_builder_v3_execution.py`
- **Purpose**：Execute exactly the frozen alpha3.19 Builder V3 requests, then offline postchecks.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha319f_builder_v3_execution.py](../scripts/run_search_plan_v24_alpha319f_builder_v3_execution.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha319g_primary_attempt_closure_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha319g_primary_attempt_closure_offline.py`
- **Purpose**：Freeze the alpha3.19 primary-attempt closure without scientific execution.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha319g_primary_attempt_closure_offline.py](../scripts/run_search_plan_v24_alpha319g_primary_attempt_closure_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha320_master_prereg_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha320_master_prereg_offline.py`
- **Purpose**：Freeze the seen-data alpha3.20 development master, without model execution.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha320_master_prereg_offline.py](../scripts/run_search_plan_v24_alpha320_master_prereg_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha320a_evidence_reference_v4_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha320a_evidence_reference_v4_offline.py`
- **Purpose**：Offline, seen-data validation of the prospective V4 evidence locator.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha320a_evidence_reference_v4_offline.py](../scripts/run_search_plan_v24_alpha320a_evidence_reference_v4_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha320b_prompt_freeze_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha320b_prompt_freeze_offline.py`
- **Purpose**：Freeze three seen-data Builder V4 variants and 42 requests, offline only.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha320b_prompt_freeze_offline.py](../scripts/run_search_plan_v24_alpha320b_prompt_freeze_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha320c_builder_v4_execution.py`

- **Command**：`python scripts/run_search_plan_v24_alpha320c_builder_v4_execution.py`
- **Purpose**：Execute the 42 byte-frozen alpha3.20C Builder V4 development requests.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha320c_builder_v4_execution.py](../scripts/run_search_plan_v24_alpha320c_builder_v4_execution.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha320d_deterministic_variant_evaluation_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha320d_deterministic_variant_evaluation_offline.py`
- **Purpose**：Offline, seen-data Builder V4 evaluation; no semantic or provider calls.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha320d_deterministic_variant_evaluation_offline.py](../scripts/run_search_plan_v24_alpha320d_deterministic_variant_evaluation_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha320e11_incomplete_semantic_response_audit_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha320e11_incomplete_semantic_response_audit_offline.py`
- **Purpose**：Offline, non-scientific audit of the frozen alpha3.20E1 invalid response.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha320e11_incomplete_semantic_response_audit_offline.py](../scripts/run_search_plan_v24_alpha320e11_incomplete_semantic_response_audit_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha320e1_semantic_adjudication_execution.py`

- **Command**：`python scripts/run_search_plan_v24_alpha320e1_semantic_adjudication_execution.py`
- **Purpose**：Execute exactly 28 frozen blinded semantic-adjudication requests.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha320e1_semantic_adjudication_execution.py](../scripts/run_search_plan_v24_alpha320e1_semantic_adjudication_execution.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha320e1r1_full_blinded_semantic_replication_execution.py`

- **Command**：`python scripts/run_search_plan_v24_alpha320e1r1_full_blinded_semantic_replication_execution.py`
- **Purpose**：Execute only the 28 root-bound E1R blinded replication requests.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha320e1r1_full_blinded_semantic_replication_execution.py](../scripts/run_search_plan_v24_alpha320e1r1_full_blinded_semantic_replication_execution.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha320e1r_full_blinded_semantic_replication_prereg_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha320e1r_full_blinded_semantic_replication_prereg_offline.py`
- **Purpose**：Freeze a new complete blinded semantic replication, without provider calls.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha320e1r_full_blinded_semantic_replication_prereg_offline.py](../scripts/run_search_plan_v24_alpha320e1r_full_blinded_semantic_replication_prereg_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha320e2_replication_unblind_aggregate_select_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha320e2_replication_unblind_aggregate_select_offline.py`
- **Purpose**：Derive blinded E1R1 states, freeze them, then unblind and select offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha320e2_replication_unblind_aggregate_select_offline.py](../scripts/run_search_plan_v24_alpha320e2_replication_unblind_aggregate_select_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha320e_semantic_adjudication_prereg_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha320e_semantic_adjudication_prereg_offline.py`
- **Purpose**：Freeze 28 blinded development semantic-fidelity requests; offline only.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha320e_semantic_adjudication_prereg_offline.py](../scripts/run_search_plan_v24_alpha320e_semantic_adjudication_prereg_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha320f1_selected_prompt_hash_authority_audit_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha320f1_selected_prompt_hash_authority_audit_offline.py`
- **Purpose**：Audit frozen Builder V4 selected-prompt hash authority without mutation.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha320f1_selected_prompt_hash_authority_audit_offline.py](../scripts/run_search_plan_v24_alpha320f1_selected_prompt_hash_authority_audit_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha320f_final_builder_v4_contract_freeze_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha320f_final_builder_v4_contract_freeze_offline.py`
- **Purpose**：Freeze the selected Builder V4 development contract without inference.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha320f_final_builder_v4_contract_freeze_offline.py](../scripts/run_search_plan_v24_alpha320f_final_builder_v4_contract_freeze_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha321_master_prereg_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha321_master_prereg_offline.py`
- **Purpose**：Freeze alpha3.21 fresh-primary master protocol; never perform acquisition.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha321_master_prereg_offline.py](../scripts/run_search_plan_v24_alpha321_master_prereg_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha321_terminal_closure_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha321_terminal_closure_offline.py`
- **Purpose**：Append-only terminal closure. Read frozen states; never execute their policies.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha321_terminal_closure_offline.py](../scripts/run_search_plan_v24_alpha321_terminal_closure_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha321a1_source_acquisition.py`

- **Command**：`python scripts/run_search_plan_v24_alpha321a1_source_acquisition.py`
- **Purpose**：Execute only frozen alpha3.21A PubMed ESearch pages, fail closed.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha321a1_source_acquisition.py](../scripts/run_search_plan_v24_alpha321a1_source_acquisition.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha321a_source_acquisition_prereg_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha321a_source_acquisition_prereg_offline.py`
- **Purpose**：Freeze alpha3.21A PubMed request universe without network execution.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha321a_source_acquisition_prereg_offline.py](../scripts/run_search_plan_v24_alpha321a_source_acquisition_prereg_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha321b_source_selection_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha321b_source_selection_offline.py`
- **Purpose**：Frozen alpha3.21B PMID-only ownership, historical exclusion and sampling.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha321b_source_selection_offline.py](../scripts/run_search_plan_v24_alpha321b_source_selection_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha321c1_authority_resolution_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha321c1_authority_resolution_offline.py`
- **Purpose**：Prospectively freeze only the two alpha3.21C execution-authority overlays.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha321c1_authority_resolution_offline.py](../scripts/run_search_plan_v24_alpha321c1_authority_resolution_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha321c2_metadata_execution.py`

- **Command**：`python scripts/run_search_plan_v24_alpha321c2_metadata_execution.py`
- **Purpose**：Execute the immutable 72-request PubMed universe under frozen C.1 authority.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha321c2_metadata_execution.py](../scripts/run_search_plan_v24_alpha321c2_metadata_execution.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha321c_metadata_prereg_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha321c_metadata_prereg_offline.py`
- **Purpose**：Freeze the alpha3.21C request universe and audit inherited execution authority.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha321c_metadata_prereg_offline.py](../scripts/run_search_plan_v24_alpha321c_metadata_prereg_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha321d1_identity_authority_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha321d1_identity_authority_offline.py`
- **Purpose**：Freeze prospective D2 identity authority; never create requests or observe JATS.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha321d1_identity_authority_offline.py](../scripts/run_search_plan_v24_alpha321d1_identity_authority_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha321d21_runtime_failure_audit_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha321d21_runtime_failure_audit_offline.py`
- **Purpose**：Read-only D2 failure-authority audit; never implement or execute recovery.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha321d21_runtime_failure_audit_offline.py](../scripts/run_search_plan_v24_alpha321d21_runtime_failure_audit_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha321d22_final_retry_authority_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha321d22_final_retry_authority_offline.py`
- **Purpose**：Final pre-D2 retry-authority archaeology, offline and append-only.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha321d22_final_retry_authority_offline.py](../scripts/run_search_plan_v24_alpha321d22_final_retry_authority_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha321d2_pmc_execution.py`

- **Command**：`python scripts/run_search_plan_v24_alpha321d2_pmc_execution.py`
- **Purpose**：Execute frozen D requests with the D.1 identity overlay, stopping before 21E.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha321d2_pmc_execution.py](../scripts/run_search_plan_v24_alpha321d2_pmc_execution.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha321d_prereg_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha321d_prereg_offline.py`
- **Purpose**：Offline D policy/request freeze, blocking unbound JATS PMID/DOI semantics.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha321d_prereg_offline.py](../scripts/run_search_plan_v24_alpha321d_prereg_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha322_body_length_repair_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322_body_length_repair_offline.py`
- **Purpose**：Offline development repair accounting; never an independent release gate.
- **Required arguments**：`parser.add_argument("operation",choices=("prepare","iteration","focused","matrix","freeze","scenario"))`
- **Optional arguments**：`parser.add_argument("--continue-t12-conflict",action="store_true")`；`parser.add_argument("--key")`；`parser.add_argument("--output",type=Path)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322_body_length_repair_offline.py](../scripts/run_search_plan_v24_alpha322_body_length_repair_offline.py)；参数行号 311、312、313、314
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；涉及数据库/ledger 或 SQL 相关路径，未执行；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322_final_release_oracle_v2_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322_final_release_oracle_v2_offline.py`
- **Purpose**：One fail-fast independent release attempt against the frozen Oracle V2.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322_final_release_oracle_v2_offline.py](../scripts/run_search_plan_v24_alpha322_final_release_oracle_v2_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；涉及数据库/ledger 或 SQL 相关路径，未执行；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha322_independent_release_binding_v2_eof1_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322_independent_release_binding_v2_eof1_offline.py`
- **Purpose**：One fail-fast independent release attempt against the frozen Oracle V2.
- **Required arguments**：`parser.add_argument("phase", choices=("preflight", "release"))`
- **Optional arguments**：`parser.add_argument("--preflight-root")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322_independent_release_binding_v2_eof1_offline.py](../scripts/run_search_plan_v24_alpha322_independent_release_binding_v2_eof1_offline.py)；参数行号 697、698
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；涉及数据库/ledger 或 SQL 相关路径，未执行；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322_independent_release_binding_v2_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322_independent_release_binding_v2_offline.py`
- **Purpose**：One fail-fast independent release attempt against the frozen Oracle V2.
- **Required arguments**：`parser.add_argument("phase", choices=("preflight", "release"))`
- **Optional arguments**：`parser.add_argument("--preflight-root")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322_independent_release_binding_v2_offline.py](../scripts/run_search_plan_v24_alpha322_independent_release_binding_v2_offline.py)；参数行号 697、698
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；涉及数据库/ledger 或 SQL 相关路径，未执行；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322_independent_release_log_namespace_v1_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322_independent_release_log_namespace_v1_offline.py`
- **Purpose**：One fail-fast independent release attempt against the frozen Oracle V2.
- **Required arguments**：`parser.add_argument("phase", choices=("preflight", "release"))`
- **Optional arguments**：`parser.add_argument("--preflight-root")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322_independent_release_log_namespace_v1_offline.py](../scripts/run_search_plan_v24_alpha322_independent_release_log_namespace_v1_offline.py)；参数行号 698、699
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；涉及数据库/ledger 或 SQL 相关路径，未执行；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322_length_repair_full_59_diagnostic_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322_length_repair_full_59_diagnostic_offline.py`
- **Purpose**：One authorized development matrix over the byte-frozen length repair.
- **Required arguments**：`parser.add_argument("operation", choices=("execute", "freeze"))`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322_length_repair_full_59_diagnostic_offline.py](../scripts/run_search_plan_v24_alpha322_length_repair_full_59_diagnostic_offline.py)；参数行号 231
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322_master_prereg_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322_master_prereg_offline.py`
- **Purpose**：Freeze a declarative engineering master, not a new transport implementation.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322_master_prereg_offline.py](../scripts/run_search_plan_v24_alpha322_master_prereg_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha322_t11_validator_outcome_repair_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322_t11_validator_outcome_repair_offline.py`
- **Purpose**：Bounded development verification/freeze; never run the 59-scenario matrix.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322_t11_validator_outcome_repair_offline.py](../scripts/run_search_plan_v24_alpha322_t11_validator_outcome_repair_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；涉及数据库/ledger 或 SQL 相关路径，未执行；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha322_t12_contract_execution_v2_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322_t12_contract_execution_v2_offline.py`
- **Purpose**：Execution-wrapper correction only: repository-scoped synthetic scratch.
- **Required arguments**：`parser.add_argument("operation", choices=("bind", "execute", "freeze"))`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322_t12_contract_execution_v2_offline.py](../scripts/run_search_plan_v24_alpha322_t12_contract_execution_v2_offline.py)；参数行号 55
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322_t12_contract_resolution_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322_t12_contract_resolution_offline.py`
- **Purpose**：Offline validation-contract development, never an independent release gate.
- **Required arguments**：`parser.add_argument("operation", choices=("prepare", "execute", "freeze"))`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322_t12_contract_resolution_offline.py](../scripts/run_search_plan_v24_alpha322_t12_contract_resolution_offline.py)；参数行号 410
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；涉及数据库/ledger 或 SQL 相关路径，未执行；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322_t12_full_development_diagnostic_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322_t12_full_development_diagnostic_offline.py`
- **Purpose**：Development-only execute then report/freeze; never an independent release.
- **Required arguments**：`parser.add_argument("operation", choices=("execute", "freeze"))`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322_t12_full_development_diagnostic_offline.py](../scripts/run_search_plan_v24_alpha322_t12_full_development_diagnostic_offline.py)；参数行号 279
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322a_transport_observability_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322a_transport_observability_offline.py`
- **Purpose**：Alpha3.22A implementation freeze. Synthetic/offline only, no live wiring.
- **Required arguments**：`parser.add_argument("--verification", required=True, type=Path)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322a_transport_observability_offline.py](../scripts/run_search_plan_v24_alpha322a_transport_observability_offline.py)；参数行号 371
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322b_exception_mapping_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322b_exception_mapping_offline.py`
- **Purpose**：Inventory, exercise and freeze the unwired 22B mapper without network.
- **Required arguments**：`parser.add_argument("--verification", type=Path, required=True)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322b_exception_mapping_offline.py](../scripts/run_search_plan_v24_alpha322b_exception_mapping_offline.py)；参数行号 529
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322c_attempt_journal_resume_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322c_attempt_journal_resume_offline.py`
- **Purpose**：Offline crash fixtures and append-only 22C implementation freeze.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--verification", type=Path)`；`parser.add_argument("--inspect-journal", type=Path)`；`parser.add_argument("--synthetic-crash", type=Path)`；`parser.add_argument("--case", choices=CRASH_CASES)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322c_attempt_journal_resume_offline.py](../scripts/run_search_plan_v24_alpha322c_attempt_journal_resume_offline.py)；参数行号 487、488、489、490
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322d_independent_fault_injection_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322d_independent_fault_injection_offline.py`
- **Purpose**：Independent, stop-on-first-critical-mismatch validation of frozen A/B/C.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--freeze-specification", action="store_true")`；`parser.add_argument("--verification", type=Path)`；`parser.add_argument("--recover", type=Path)`；`parser.add_argument("--crash-child")`；`parser.add_argument("--reproduce")`；`parser.add_argument("--output", type=Path)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322d_independent_fault_injection_offline.py](../scripts/run_search_plan_v24_alpha322d_independent_fault_injection_offline.py)；参数行号 825、826、827、828、829、830
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322dr2_full_independent_revalidation_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322dr2_full_independent_revalidation_offline.py`
- **Purpose**：One immutable offline release attempt; no runtime repair or scenario rerun.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322dr2_full_independent_revalidation_offline.py](../scripts/run_search_plan_v24_alpha322dr2_full_independent_revalidation_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；涉及数据库/ledger 或 SQL 相关路径，未执行；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha322dr_independent_59_scenario_revalidation_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322dr_independent_59_scenario_revalidation_offline.py`
- **Purpose**：One-shot independent D-R release validation. Never edit or retry a failure.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322dr_independent_59_scenario_revalidation_offline.py](../scripts/run_search_plan_v24_alpha322dr_independent_59_scenario_revalidation_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha322e_seen_replay_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322e_seen_replay_offline.py`
- **Purpose**：Evidence-limited 22E replay; never manufacture a historical HTTP envelope.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--fresh-read")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322e_seen_replay_offline.py](../scripts/run_search_plan_v24_alpha322e_seen_replay_offline.py)；参数行号 418
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322r0_phase_binding_repair_design_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322r0_phase_binding_repair_design_offline.py`
- **Purpose**：Read frozen T05, freeze a versioned repair DESIGN, then stop.
- **Required arguments**：`parser.add_argument("--verification", type=Path, required=True)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322r0_phase_binding_repair_design_offline.py](../scripts/run_search_plan_v24_alpha322r0_phase_binding_repair_design_offline.py)；参数行号 770
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_search_plan_v24_alpha322r11_runtime_identity_failure_audit_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322r11_runtime_identity_failure_audit_offline.py`
- **Purpose**：Forensic R1.1 audit only: saved bytes, static sources and schema tests.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322r11_runtime_identity_failure_audit_offline.py](../scripts/run_search_plan_v24_alpha322r11_runtime_identity_failure_audit_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha322r1_versioned_phase_binding_repair_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322r1_versioned_phase_binding_repair_offline.py`
- **Purpose**：One append-only offline R1 implementation/fixture/regression freeze.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322r1_versioned_phase_binding_repair_offline.py](../scripts/run_search_plan_v24_alpha322r1_versioned_phase_binding_repair_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_alpha322r2_minimal_runtime_identity_fix_offline.py`

- **Command**：`python scripts/run_search_plan_v24_alpha322r2_minimal_runtime_identity_fix_offline.py`
- **Purpose**：Bounded R2 engineering execution/freeze. No scientific or 22D-R run.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_alpha322r2_minimal_runtime_identity_fix_offline.py](../scripts/run_search_plan_v24_alpha322r2_minimal_runtime_identity_fix_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_search_plan_v24_prospective_acquisition.py`

- **Command**：`python scripts/run_search_plan_v24_prospective_acquisition.py`
- **Purpose**：Prospective-only entry point. Default is read-only inspection, not dispatch.
- **Required arguments**：`parser.add_argument("directory", type=Path)`
- **Optional arguments**：`parser.add_argument("--manifest", type=Path)`；`parser.add_argument("--execute", action="store_true")`；`parser.add_argument("--resume", action="store_true")`；`parser.add_argument("--authorize-live-network", action="store_true",                         help="Separate explicit authorization; never implied by offline acceptance")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_search_plan_v24_prospective_acquisition.py](../scripts/run_search_plan_v24_prospective_acquisition.py)；参数行号 13、14、15、16、17
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/run_source_grounded_linkage_resolution_annotation_triage_v1.py`

- **Command**：`python scripts/run_source_grounded_linkage_resolution_annotation_triage_v1.py`
- **Purpose**：Build the source-grounded linkage/method triage v1 offline run.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_source_grounded_linkage_resolution_annotation_triage_v1.py](../scripts/run_source_grounded_linkage_resolution_annotation_triage_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/run_source_reingestion_annotation_queue_refinement_v1.py`

- **Command**：`python scripts/run_source_reingestion_annotation_queue_refinement_v1.py`
- **Purpose**：Build Source Reingestion and Core Annotation Queue Refinement v1 offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/run_source_reingestion_annotation_queue_refinement_v1.py](../scripts/run_source_reingestion_annotation_queue_refinement_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha310_preregister_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha310_preregister_offline.py`
- **Purpose**：Freeze alpha3.10 retrieval preregistration; reads policy and query artifacts only.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha310_preregister_offline.py](../scripts/search_plan_v24_alpha310_preregister_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha311_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha311_offline.py`
- **Purpose**：Freeze alpha3.11 corpus binding and bounded lexical realization offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha311_offline.py](../scripts/search_plan_v24_alpha311_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha312_preregister_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha312_preregister_offline.py`
- **Purpose**：Preregister alpha3.11 lexicalized retrieval without inspecting results.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha312_preregister_offline.py](../scripts/search_plan_v24_alpha312_preregister_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha313_preregister_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha313_preregister_offline.py`
- **Purpose**：Offline alpha3.13 harmonized, arm-blinded review preregistration.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha313_preregister_offline.py](../scripts/search_plan_v24_alpha313_preregister_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha314a_review_identity_binding_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha314a_review_identity_binding_offline.py`
- **Purpose**：Post-failure, offline-only review response identity-binding amendment.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha314a_review_identity_binding_offline.py](../scripts/search_plan_v24_alpha314a_review_identity_binding_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha314c_batch3_schema_autopsy_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha314c_batch3_schema_autopsy_offline.py`
- **Purpose**：Offline-only alpha3.14c schema-failure autopsy, without arm or metric access.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha314c_batch3_schema_autopsy_offline.py](../scripts/search_plan_v24_alpha314c_batch3_schema_autopsy_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha314d_pass_b_output_contract_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha314d_pass_b_output_contract_offline.py`
- **Purpose**：Offline-only Pass B machine-output contract hardening after schema failure.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha314d_pass_b_output_contract_offline.py](../scripts/search_plan_v24_alpha314d_pass_b_output_contract_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha315_interpret_harmonized_results_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha315_interpret_harmonized_results_offline.py`
- **Purpose**：Offline, source-bound interpretation of frozen harmonized review outputs.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha315_interpret_harmonized_results_offline.py](../scripts/search_plan_v24_alpha315_interpret_harmonized_results_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha316_preregister_fresh_heldout_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha316_preregister_fresh_heldout_offline.py`
- **Purpose**：Freeze architecture and audit fresh-heldout eligibility without retrieval.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha316_preregister_fresh_heldout_offline.py](../scripts/search_plan_v24_alpha316_preregister_fresh_heldout_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha317_preregister_new_pool_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha317_preregister_new_pool_offline.py`
- **Purpose**：Freeze a source-blinded new-proposition-pool protocol, without execution.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha317_preregister_new_pool_offline.py](../scripts/search_plan_v24_alpha317_preregister_new_pool_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha317a_preflight_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha317a_preflight_offline.py`
- **Purpose**：Offline, prospective alpha3.17a execution preflight. Never performs I/O to network.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha317a_preflight_offline.py](../scripts/search_plan_v24_alpha317a_preflight_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha317b_cardinality_audit_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha317b_cardinality_audit_offline.py`
- **Purpose**：Fail-closed alpha3.17b cardinality audit; no adjudication protocol is minted.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha317b_cardinality_audit_offline.py](../scripts/search_plan_v24_alpha317b_cardinality_audit_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha317c_reconcile_builder_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha317c_reconcile_builder_offline.py`
- **Purpose**：Prospectively reconcile builder cardinality without changing frozen ancestors.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha317c_reconcile_builder_offline.py](../scripts/search_plan_v24_alpha317c_reconcile_builder_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha317d_preregister_quality_v2_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha317d_preregister_quality_v2_offline.py`
- **Purpose**：Freeze independent source-local proposition quality adjudication V2 offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha317d_preregister_quality_v2_offline.py](../scripts/search_plan_v24_alpha317d_preregister_quality_v2_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318a1_resolve_source_contracts_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318a1_resolve_source_contracts_offline.py`
- **Purpose**：Prospectively freeze alpha3.18A.1 source contracts without network or model calls.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318a1_resolve_source_contracts_offline.py](../scripts/search_plan_v24_alpha318a1_resolve_source_contracts_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318a2_rebuild_source_prereg_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318a2_rebuild_source_prereg_offline.py`
- **Purpose**：Audit alpha3.18A.2 bindings offline; fail closed on unfrozen runtime policy.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318a2_rebuild_source_prereg_offline.py](../scripts/search_plan_v24_alpha318a2_rebuild_source_prereg_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318a3_finalize_source_prereg_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318a3_finalize_source_prereg_offline.py`
- **Purpose**：Freeze alpha3.18A.3 correction-reference rule and source execution manifest offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318a3_finalize_source_prereg_offline.py](../scripts/search_plan_v24_alpha318a3_finalize_source_prereg_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318a4_freeze_query_runtime_amendment_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318a4_freeze_query_runtime_amendment_offline.py`
- **Purpose**：Freeze a prospective source-query syntax and ESearch response-validity amendment.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318a4_freeze_query_runtime_amendment_offline.py](../scripts/search_plan_v24_alpha318a4_freeze_query_runtime_amendment_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318a5_replay_primary_identity_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318a5_replay_primary_identity_offline.py`
- **Purpose**：Freeze alpha3.18A.5 from V2 bytes only; never makes a network request.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318a5_replay_primary_identity_offline.py](../scripts/search_plan_v24_alpha318a5_replay_primary_identity_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318a6_replay_license_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318a6_replay_license_offline.py`
- **Purpose**：Freeze alpha3.18A.6 license V2 and downstream replay from V3 bytes only.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318a6_replay_license_offline.py](../scripts/search_plan_v24_alpha318a6_replay_license_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318a_audit_source_frame_response_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318a_audit_source_frame_response_offline.py`
- **Purpose**：Preserve and invalidate a frozen source run that accepted NCBI ESearch errors.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318a_audit_source_frame_response_offline.py](../scripts/search_plan_v24_alpha318a_audit_source_frame_response_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318a_audit_source_prereg_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318a_audit_source_prereg_offline.py`
- **Purpose**：Fail-closed audit of alpha3.18A source-acquisition execution authority.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318a_audit_source_prereg_offline.py](../scripts/search_plan_v24_alpha318a_audit_source_prereg_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318a_execute_ncbi_source_acquisition.py`

- **Command**：`python scripts/search_plan_v24_alpha318a_execute_ncbi_source_acquisition.py`
- **Purpose**：Execute the frozen alpha3.18A.3 NCBI-only source-acquisition manifest.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318a_execute_ncbi_source_acquisition.py](../scripts/search_plan_v24_alpha318a_execute_ncbi_source_acquisition.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318a_v2_audit_metadata_identity_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318a_v2_audit_metadata_identity_offline.py`
- **Purpose**：Independently audit V2 metadata identity extraction without modifying the run.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318a_v2_audit_metadata_identity_offline.py](../scripts/search_plan_v24_alpha318a_v2_audit_metadata_identity_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318a_v2_execute_ncbi_source_acquisition.py`

- **Command**：`python scripts/search_plan_v24_alpha318a_v2_execute_ncbi_source_acquisition.py`
- **Purpose**：Complete V2 NCBI-only source rerun from the frozen first query and page.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318a_v2_execute_ncbi_source_acquisition.py](../scripts/search_plan_v24_alpha318a_v2_execute_ncbi_source_acquisition.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318a_v3_post_metadata_ncbi_continuation.py`

- **Command**：`python scripts/search_plan_v24_alpha318a_v3_post_metadata_ncbi_continuation.py`
- **Purpose**：Execute authorized alpha3.18A V3 continuation from the frozen 42-source list.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318a_v3_post_metadata_ncbi_continuation.py](../scripts/search_plan_v24_alpha318a_v3_post_metadata_ncbi_continuation.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318b1_audit_grounding_contract_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318b1_audit_grounding_contract_offline.py`
- **Purpose**：Offline alpha3.18B.1 grounding interface audit and prospective V3 freeze.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318b1_audit_grounding_contract_offline.py](../scripts/search_plan_v24_alpha318b1_audit_grounding_contract_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318b_preregister_builder_execution_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318b_preregister_builder_execution_offline.py`
- **Purpose**：Bind 28 frozen V4 Builder requests to prospective alpha3.18B execution.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318b_preregister_builder_execution_offline.py](../scripts/search_plan_v24_alpha318b_preregister_builder_execution_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318c1_audit_quality_response_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318c1_audit_quality_response_offline.py`
- **Purpose**：Read-only structural/authority audit of the failed alpha3.18C response.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318c1_audit_quality_response_offline.py](../scripts/search_plan_v24_alpha318c1_audit_quality_response_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318c2_close_failed_attempt_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318c2_close_failed_attempt_offline.py`
- **Purpose**：Freeze interpretation and closure of the incomplete alpha3.18 attempt.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318c2_close_failed_attempt_offline.py](../scripts/search_plan_v24_alpha318c2_close_failed_attempt_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha318c_preregister_quality_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha318c_preregister_quality_offline.py`
- **Purpose**：Offline, fail-closed alpha3.18C Quality execution preregistration.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha318c_preregister_quality_offline.py](../scripts/search_plan_v24_alpha318c_preregister_quality_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha319_master_preregister_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha319_master_preregister_offline.py`
- **Purpose**：Freeze the prospective alpha3.19 master plan without network or inference.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha319_master_preregister_offline.py](../scripts/search_plan_v24_alpha319_master_preregister_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha319a1_audit_backend_failure_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha319a1_audit_backend_failure_offline.py`
- **Purpose**：Offline audit of the closed alpha3.19A ESearch backend failure.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha319a1_audit_backend_failure_offline.py](../scripts/search_plan_v24_alpha319a1_audit_backend_failure_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha319a_preregister_source_acquisition_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha319a_preregister_source_acquisition_offline.py`
- **Purpose**：Preregister alpha3.19A NCBI acquisition, without making network calls.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha319a_preregister_source_acquisition_offline.py](../scripts/search_plan_v24_alpha319a_preregister_source_acquisition_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/search_plan_v24_alpha322_length_bound_harness_v1.py`

- **Command**：`python scripts/search_plan_v24_alpha322_length_bound_harness_v1.py`
- **Purpose**：Independent D-R2 harness: original faults, frozen latest validator runtime.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--recover", type=Path)`；`parser.add_argument("--crash-child")`；`parser.add_argument("--integrated-child")`；`parser.add_argument("--output", type=Path)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha322_length_bound_harness_v1.py](../scripts/search_plan_v24_alpha322_length_bound_harness_v1.py)；参数行号 689、690、691、692
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/search_plan_v24_alpha322_length_bound_r2_integration_v1.py`

- **Command**：`python scripts/search_plan_v24_alpha322_length_bound_r2_integration_v1.py`
- **Purpose**：Explicit offline V2 controller fixtures and fresh-process read-only entrypoint.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--inspect")`；`parser.add_argument("--crash-before-terminal")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha322_length_bound_r2_integration_v1.py](../scripts/search_plan_v24_alpha322_length_bound_r2_integration_v1.py)；参数行号 181、182
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/search_plan_v24_alpha322_length_bound_t11_integration_v1.py`

- **Command**：`python scripts/search_plan_v24_alpha322_length_bound_t11_integration_v1.py`
- **Purpose**：Offline development adapter/reader, explicitly isolated from frozen R2/DR.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--inspect", type=Path)`；`parser.add_argument("--crash-T11", type=Path)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha322_length_bound_t11_integration_v1.py](../scripts/search_plan_v24_alpha322_length_bound_t11_integration_v1.py)；参数行号 149、150
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/search_plan_v24_alpha322_t11_validator_outcome_integration_v1.py`

- **Command**：`python scripts/search_plan_v24_alpha322_t11_validator_outcome_integration_v1.py`
- **Purpose**：Offline development adapter/reader, explicitly isolated from frozen R2/DR.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--inspect", type=Path)`；`parser.add_argument("--crash-T11", type=Path)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha322_t11_validator_outcome_integration_v1.py](../scripts/search_plan_v24_alpha322_t11_validator_outcome_integration_v1.py)；参数行号 148、149
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/search_plan_v24_alpha322_t12_binding_diagnostic_v1.py`

- **Command**：`python scripts/search_plan_v24_alpha322_t12_binding_diagnostic_v1.py`
- **Purpose**：Offline evidence-only T12 adapter; never changes frozen transport inputs.
- **Required arguments**：`parser.add_argument("--scenario", required=True)`；`parser.add_argument("--output", required=True, type=Path)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha322_t12_binding_diagnostic_v1.py](../scripts/search_plan_v24_alpha322_t12_binding_diagnostic_v1.py)；参数行号 166、167
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/search_plan_v24_alpha322dr2_independent_harness.py`

- **Command**：`python scripts/search_plan_v24_alpha322dr2_independent_harness.py`
- **Purpose**：Independent D-R2 harness: original faults, frozen latest validator runtime.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--recover", type=Path)`；`parser.add_argument("--crash-child")`；`parser.add_argument("--integrated-child")`；`parser.add_argument("--output", type=Path)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha322dr2_independent_harness.py](../scripts/search_plan_v24_alpha322dr2_independent_harness.py)；参数行号 686、687、688、689
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/search_plan_v24_alpha322dr_r2_independent_harness.py`

- **Command**：`python scripts/search_plan_v24_alpha322dr_r2_independent_harness.py`
- **Purpose**：Independent D-R harness: original external faults, actual frozen R2 runtime.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--recover", type=Path)`；`parser.add_argument("--crash-child")`；`parser.add_argument("--output", type=Path)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha322dr_r2_independent_harness.py](../scripts/search_plan_v24_alpha322dr_r2_independent_harness.py)；参数行号 638、639、640
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/search_plan_v24_alpha322r1_versioned_phase_binding_integration.py`

- **Command**：`python scripts/search_plan_v24_alpha322r1_versioned_phase_binding_integration.py`
- **Purpose**：Explicit offline V2 controller fixtures and fresh-process read-only entrypoint.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--inspect")`；`parser.add_argument("--crash-before-terminal")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha322r1_versioned_phase_binding_integration.py](../scripts/search_plan_v24_alpha322r1_versioned_phase_binding_integration.py)；参数行号 174、175
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/search_plan_v24_alpha322r2_versioned_runtime_identity_integration.py`

- **Command**：`python scripts/search_plan_v24_alpha322r2_versioned_runtime_identity_integration.py`
- **Purpose**：Explicit offline V2 controller fixtures and fresh-process read-only entrypoint.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--inspect")`；`parser.add_argument("--crash-before-terminal")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha322r2_versioned_runtime_identity_integration.py](../scripts/search_plan_v24_alpha322r2_versioned_runtime_identity_integration.py)；参数行号 179、180
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/search_plan_v24_alpha39_offline.py`

- **Command**：`python scripts/search_plan_v24_alpha39_offline.py`
- **Purpose**：Freeze alpha3.9 counterfactual query families without any network access.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/search_plan_v24_alpha39_offline.py](../scripts/search_plan_v24_alpha39_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/stage0_5_fetch_abstracts.py`

- **Command**：`python scripts/stage0_5_fetch_abstracts.py`
- **Purpose**：Legacy Stage0 abstract path forwarding to dynamic acquisition.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/stage0_5_fetch_abstracts.py](../scripts/stage0_5_fetch_abstracts.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/stage0_fetch_pmc.py`

- **Command**：`python scripts/stage0_fetch_pmc.py`
- **Purpose**：Legacy Stage0 PMC path forwarding to dynamic acquisition.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/stage0_fetch_pmc.py](../scripts/stage0_fetch_pmc.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/stage1_clean_weight.py`

- **Command**：`python scripts/stage1_clean_weight.py`
- **Purpose**：LEGACY ONLY. Not imported or used by System A runtime reasoning.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/stage1_clean_weight.py](../scripts/stage1_clean_weight.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/stage2_l1_extract.py`

- **Command**：`python scripts/stage2_l1_extract.py`
- **Purpose**：Legacy Stage2 command forwarding to :mod:`code_engine.cli.extract`.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/stage2_l1_extract.py](../scripts/stage2_l1_extract.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：通过内部函数/固定 main 执行，副作用未动态验证；不可视为只读命令。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/stage3_l1_5_refine.py`

- **Command**：`python scripts/stage3_l1_5_refine.py`
- **Purpose**：Legacy Stage3 CLI forwarding to the package compatibility refiner.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/stage3_l1_5_refine.py](../scripts/stage3_l1_5_refine.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：通过内部函数/固定 main 执行，副作用未动态验证；不可视为只读命令。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/stage4_l2_normalize.py`

- **Command**：`python scripts/stage4_l2_normalize.py`
- **Purpose**：C.O.D.E. Master Input Script - Stage 4: Layer 2 & Layer 3 Unified Realignment Orchestrator
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--config-path", default="configs/normalization/l2_l3_ontology_rules.json")`；`parser.add_argument("--allow-fallback", action="store_true")`；`parser.add_argument("--strict-config", action="store_true", default=True)`；`parser.add_argument("--no-strict-config", dest="strict_config", action="store_false")`；`resolver_group.add_argument("--resolver-cascade", action="store_true", default=True)`；`resolver_group.add_argument("--legacy-synonym-only", action="store_true")`；`parser.add_argument("--include-low-confidence", action="store_true")`；`parser.add_argument("--entity-registry-path", default="configs/normalization/entity_registry.json")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/stage4_l2_normalize.py](../scripts/stage4_l2_normalize.py)；参数行号 22、23、24、25、27、28、29、30
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：通过内部函数/固定 main 执行，副作用未动态验证；不可视为只读命令。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `scripts/stage6_l4_infer.py`

- **Command**：`python scripts/stage6_l4_infer.py`
- **Purpose**：C.O.D.E. Master Input Script - Stage 6: Layer 4 Graph Regularized Hypothesis Search Orchestrator
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/stage6_l4_infer.py](../scripts/stage6_l4_infer.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：通过内部函数/固定 main 执行，副作用未动态验证；不可视为只读命令。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/stage7_l5_verify.py`

- **Command**：`python scripts/stage7_l5_verify.py`
- **Purpose**：C.O.D.E. Master Input Script - Stage 7: Layer 5 Necessary Multi-Omics Verification Orchestrator
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/stage7_l5_verify.py](../scripts/stage7_l5_verify.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：通过内部函数/固定 main 执行，副作用未动态验证；不可视为只读命令。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/stage8_l6_results.py`

- **Command**：`python scripts/stage8_l6_results.py`
- **Purpose**：C.O.D.E. Pipeline Runner - Stage 8: Layer 6 Exporter Orchestrator
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/stage8_l6_results.py](../scripts/stage8_l6_results.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/unblind_search_plan_v24_alpha314e_harmonized_review.py`

- **Command**：`python scripts/unblind_search_plan_v24_alpha314e_harmonized_review.py`
- **Purpose**：After verified blinded freeze only: identity join and preregistered metrics.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/unblind_search_plan_v24_alpha314e_harmonized_review.py](../scripts/unblind_search_plan_v24_alpha314e_harmonized_review.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `scripts/validate_core_linkage_annotation_package_v1.py`

- **Command**：`python scripts/validate_core_linkage_annotation_package_v1.py`
- **Purpose**：Self-contained package and response validator for annotation pilot v1.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[scripts/validate_core_linkage_annotation_package_v1.py](../scripts/validate_core_linkage_annotation_package_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/analyze_search_plan_v24_dev_primary_failure_autopsy_offline.py`

- **Command**：`python tools/analyze_search_plan_v24_dev_primary_failure_autopsy_offline.py`
- **Purpose**：Offline post-evaluation autopsy of the closed v2.3-beta.2 primary failure.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/analyze_search_plan_v24_dev_primary_failure_autopsy_offline.py](../tools/analyze_search_plan_v24_dev_primary_failure_autopsy_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/audit_search_plan_v23_alpha1_1_biological_unit_refinement_offline.py`

- **Command**：`python tools/audit_search_plan_v23_alpha1_1_biological_unit_refinement_offline.py`
- **Purpose**：Freeze the outcome-informed alpha1 audit before any V1_1 production change.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/audit_search_plan_v23_alpha1_1_biological_unit_refinement_offline.py](../tools/audit_search_plan_v23_alpha1_1_biological_unit_refinement_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/audit_search_plan_v23_alpha2_1_functional_relation_refinement_offline.py`

- **Command**：`python tools/audit_search_plan_v23_alpha2_1_functional_relation_refinement_offline.py`
- **Purpose**：Freeze the outcome-informed alpha2 audit before any V1_1 production code exists.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/audit_search_plan_v23_alpha2_1_functional_relation_refinement_offline.py](../tools/audit_search_plan_v23_alpha2_1_functional_relation_refinement_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/audit_search_plan_v24_alpha1_zero_query_and_provider_offline.py`

- **Command**：`python tools/audit_search_plan_v24_alpha1_zero_query_and_provider_offline.py`
- **Purpose**：Read-only alpha1 coverage autopsy and prospective model-provider inventory.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/audit_search_plan_v24_alpha1_zero_query_and_provider_offline.py](../tools/audit_search_plan_v24_alpha1_zero_query_and_provider_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/build_search_plan_v22_heldout_v1_blinded_views_offline.py`

- **Command**：`python tools/build_search_plan_v22_heldout_v1_blinded_views_offline.py`
- **Purpose**：Add immutable, independently rendered PASS A/B views without adjudication.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/build_search_plan_v22_heldout_v1_blinded_views_offline.py](../tools/build_search_plan_v22_heldout_v1_blinded_views_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/calculate_search_plan_v22_heldout_v1_primary_metrics_offline.py`

- **Command**：`python tools/calculate_search_plan_v22_heldout_v1_primary_metrics_offline.py`
- **Purpose**：Calculate frozen held-out v1 metrics without changing scientific state.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/calculate_search_plan_v22_heldout_v1_primary_metrics_offline.py](../tools/calculate_search_plan_v22_heldout_v1_primary_metrics_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/calculate_search_plan_v23_beta_2_primary_heldout_v2_metrics_offline.py`

- **Command**：`python tools/calculate_search_plan_v23_beta_2_primary_heldout_v2_metrics_offline.py`
- **Purpose**：Merge frozen held-out-v2 adjudications and unblind preregistered metrics offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/calculate_search_plan_v23_beta_2_primary_heldout_v2_metrics_offline.py](../tools/calculate_search_plan_v23_beta_2_primary_heldout_v2_metrics_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/create_pass_b_primary_evaluator_workspace_offline.py`

- **Command**：`python tools/create_pass_b_primary_evaluator_workspace_offline.py`
- **Purpose**：Create a minimal physical-copy workspace for fresh PASS B evaluators.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/create_pass_b_primary_evaluator_workspace_offline.py](../tools/create_pass_b_primary_evaluator_workspace_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/export_ai_provisional_review_package.py`

- **Command**：`python tools/export_ai_provisional_review_package.py`
- **Purpose**：Export a portable source-bound development queue; never publish or run models.
- **Required arguments**：`p.add_argument('--case-id',required=True)`；`p.add_argument('--packet',nargs=2,type=Path,required=True)`；`p.add_argument('--review',nargs=2,type=Path,required=True)`；`p.add_argument('--core',nargs=2,type=Path,required=True)`；`p.add_argument('--prompt',type=Path,required=True)`；`p.add_argument('--output-root',type=Path,required=True)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/export_ai_provisional_review_package.py](../tools/export_ai_provisional_review_package.py)；参数行号 9、9、10、10、11、11
- **Verification method**：实际 --help，exit 0；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_AND_VERIFIED**；存在脚本入口不等于已接入统一用户流程。

### `tools/export_pilot_scientific_dataset.py`

- **Command**：`python tools/export_pilot_scientific_dataset.py`
- **Purpose**：Reproduce restricted scientific tables from an existing validated case attempt.
- **Required arguments**：`p.add_argument('--case-dir',type=Path,required=True)`；`p.add_argument('--output',type=Path,required=True)`
- **Optional arguments**：`p.add_argument('--atlas-review-export',type=Path)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/export_pilot_scientific_dataset.py](../tools/export_pilot_scientific_dataset.py)；参数行号 9、9、9
- **Verification method**：实际 --help，exit 1；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；存在脚本入口不等于已接入统一用户流程。

```text
Traceback (most recent call last):
  File "/home/vincent/project/conflict-oriented-discovery-engine/tools/export_pilot_scientific_dataset.py", line 6, in <module>
    from code_engine.orchestration.pilot_dataset import export_attempt_dataset,verify_dataset,atlas_review_records
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/orchestration/__init__.py", line 3, in <module>
    from .case_to_atlas import CaseToAtlasOrchestrator, OrchestrationError
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/orchestration/case_to_atlas.py", line 16, in <module>
    from code_engine.fulltext.reasoning_trace import (
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/fulltext/reasoning_trace.py", line 22, in <module>
    from code_engine.integration.atlas_handoff import canonical_json, sha256_file
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/__init__.py", line 4, in <module>
    from .atlas_publish import publish_completed_scientific_run
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/atlas_publish.py", line 20, in <module>
    from code_engine.system_b.system_a_sync import sync_system_a
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/system_a_sync.py", line 13, in <module>
    from sqlalchemy import select
ModuleNotFoundError: No module named 'sqlalchemy'
```

### `tools/finalize_search_plan_v24_dev_alpha3_2_empirical_reporting_offline.py`

- **Command**：`python tools/finalize_search_plan_v24_dev_alpha3_2_empirical_reporting_offline.py`
- **Purpose**：Correct post-generation accounting without changing empirical evidence.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/finalize_search_plan_v24_dev_alpha3_2_empirical_reporting_offline.py](../tools/finalize_search_plan_v24_dev_alpha3_2_empirical_reporting_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_bounded_lexical_realization_v2_full_retrieval_from_completed_run.py`

- **Command**：`python tools/freeze_bounded_lexical_realization_v2_full_retrieval_from_completed_run.py`
- **Purpose**：Freeze a self-contained, offline report of the completed alpha3.12 NCBI run.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_bounded_lexical_realization_v2_full_retrieval_from_completed_run.py](../tools/freeze_bounded_lexical_realization_v2_full_retrieval_from_completed_run.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_pilot_historical_seen.py`

- **Command**：`python tools/freeze_pilot_historical_seen.py`
- **Purpose**：Freeze available historical exclusion surfaces into a dedicated development run.
- **Required arguments**：`p.add_argument('--output',type=Path,required=True)`
- **Optional arguments**：`p.add_argument('--repository',type=Path,default=ROOT)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_pilot_historical_seen.py](../tools/freeze_pilot_historical_seen.py)；参数行号 8、8
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/freeze_retrieval_surface_v2_technical_continuation_contract_offline.py`

- **Command**：`python tools/freeze_retrieval_surface_v2_technical_continuation_contract_offline.py`
- **Purpose**：Freeze the exact continuation/composite artifact contract without network access.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_retrieval_surface_v2_technical_continuation_contract_offline.py](../tools/freeze_retrieval_surface_v2_technical_continuation_contract_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_constraint_allocation_v1_full_retrieval_from_completed_run.py`

- **Command**：`python tools/freeze_search_constraint_allocation_v1_full_retrieval_from_completed_run.py`
- **Purpose**：Package the already completed 55-query NCBI execution without new requests.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_constraint_allocation_v1_full_retrieval_from_completed_run.py](../tools/freeze_search_constraint_allocation_v1_full_retrieval_from_completed_run.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v22_heldout_v1_cases_offline.py`

- **Command**：`python tools/freeze_search_plan_v22_heldout_v1_cases_offline.py`
- **Purpose**：Pre-register eight unseen held-out cases and frozen queries without retrieval.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v22_heldout_v1_cases_offline.py](../tools/freeze_search_plan_v22_heldout_v1_cases_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v22_heldout_v1_neutral_review_offline.py`

- **Command**：`python tools/freeze_search_plan_v22_heldout_v1_neutral_review_offline.py`
- **Purpose**：Freeze held-out v1 neutral packets and package five offline review batches.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v22_heldout_v1_neutral_review_offline.py](../tools/freeze_search_plan_v22_heldout_v1_neutral_review_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v22_heldout_v1_pass_a_offline.py`

- **Command**：`python tools/freeze_search_plan_v22_heldout_v1_pass_a_offline.py`
- **Purpose**：Import supplied PASS A labels verbatim; verify and freeze without evaluation.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v22_heldout_v1_pass_a_offline.py](../tools/freeze_search_plan_v22_heldout_v1_pass_a_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v22_heldout_v1_pass_b_offline.py`

- **Command**：`python tools/freeze_search_plan_v22_heldout_v1_pass_b_offline.py`
- **Purpose**：Import, structurally validate, and freeze supplied PASS B adjudications offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v22_heldout_v1_pass_b_offline.py](../tools/freeze_search_plan_v22_heldout_v1_pass_b_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v22_heldout_v1_primary_results_offline.py`

- **Command**：`python tools/freeze_search_plan_v22_heldout_v1_primary_results_offline.py`
- **Purpose**：Merge frozen metadata and PASS A/B by packet_id; freeze without metrics.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v22_heldout_v1_primary_results_offline.py](../tools/freeze_search_plan_v22_heldout_v1_primary_results_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v22_to_v23_error_analysis_offline.py`

- **Command**：`python tools/freeze_search_plan_v22_to_v23_error_analysis_offline.py`
- **Purpose**：Freeze retrospective development analyses; never execute a search-plan gate.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v22_to_v23_error_analysis_offline.py](../tools/freeze_search_plan_v22_to_v23_error_analysis_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v23_beta_1_query_binding_repair_offline.py`

- **Command**：`python tools/freeze_search_plan_v23_beta_1_query_binding_repair_offline.py`
- **Purpose**：Freeze the v2.3-beta.1 scientific-target/query-compiler binding offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v23_beta_1_query_binding_repair_offline.py](../tools/freeze_search_plan_v23_beta_1_query_binding_repair_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v23_beta_2_modular_query_compiler_offline.py`

- **Command**：`python tools/freeze_search_plan_v23_beta_2_modular_query_compiler_offline.py`
- **Purpose**：Freeze v2.3-beta.2 binding, applicability, and modular query compiler.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v23_beta_2_modular_query_compiler_offline.py](../tools/freeze_search_plan_v23_beta_2_modular_query_compiler_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v23_beta_2_primary_heldout_v2_cases_offline.py`

- **Command**：`python tools/freeze_search_plan_v23_beta_2_primary_heldout_v2_cases_offline.py`
- **Purpose**：Freeze fresh primary held-out-v2 scientific cases without query-layer use.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v23_beta_2_primary_heldout_v2_cases_offline.py](../tools/freeze_search_plan_v23_beta_2_primary_heldout_v2_cases_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v23_beta_2_primary_heldout_v2_neutral_review_offline.py`

- **Command**：`python tools/freeze_search_plan_v23_beta_2_primary_heldout_v2_neutral_review_offline.py`
- **Purpose**：Freeze label-free PASS A and PASS B review surfaces for primary held-out-v2.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v23_beta_2_primary_heldout_v2_neutral_review_offline.py](../tools/freeze_search_plan_v23_beta_2_primary_heldout_v2_neutral_review_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v23_beta_2_primary_heldout_v2_queries_offline.py`

- **Command**：`python tools/freeze_search_plan_v23_beta_2_primary_heldout_v2_queries_offline.py`
- **Purpose**：Bind and freeze beta.2 primary held-out-v2 queries, strictly offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v23_beta_2_primary_heldout_v2_queries_offline.py](../tools/freeze_search_plan_v23_beta_2_primary_heldout_v2_queries_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v23_beta_heldout_v2_cases_offline.py`

- **Command**：`python tools/freeze_search_plan_v23_beta_heldout_v2_cases_offline.py`
- **Purpose**：Freeze the eight user-supplied held-out-v2 scientific targets offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v23_beta_heldout_v2_cases_offline.py](../tools/freeze_search_plan_v23_beta_heldout_v2_cases_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v23_beta_protocol_offline.py`

- **Command**：`python tools/freeze_search_plan_v23_beta_protocol_offline.py`
- **Purpose**：Freeze the v2.3-beta Policy A candidate and held-out-v2 protocol offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v23_beta_protocol_offline.py](../tools/freeze_search_plan_v23_beta_protocol_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha1_relation_searchonly_refinement_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha1_relation_searchonly_refinement_offline.py`
- **Purpose**：Freeze the offline alpha1 replay of eight immutable v2.4-dev planner outputs.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha1_relation_searchonly_refinement_offline.py](../tools/freeze_search_plan_v24_dev_alpha1_relation_searchonly_refinement_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha2_1_reasoning_config_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha2_1_reasoning_config_offline.py`
- **Purpose**：Freeze the offline alpha2.1 DeepSeek reasoning/transport amendment.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha2_1_reasoning_config_offline.py](../tools/freeze_search_plan_v24_dev_alpha2_1_reasoning_config_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha2_2_semantic_slot_compatibility_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha2_2_semantic_slot_compatibility_offline.py`
- **Purpose**：Freeze an offline-only alpha2.2 replay of the immutable case-101 payload.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha2_2_semantic_slot_compatibility_offline.py](../tools/freeze_search_plan_v24_dev_alpha2_2_semantic_slot_compatibility_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha2_3_context_role_semantics_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha2_3_context_role_semantics_offline.py`
- **Purpose**：Freeze offline alpha2.3 context-role audit and exact case-101 replay.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha2_3_context_role_semantics_offline.py](../tools/freeze_search_plan_v24_dev_alpha2_3_context_role_semantics_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha2_3_deepseek_remaining7_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha2_3_deepseek_remaining7_offline.py`
- **Purpose**：Offline unified eight-case structural freeze from eight already-frozen outputs.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha2_3_deepseek_remaining7_offline.py](../tools/freeze_search_plan_v24_dev_alpha2_3_deepseek_remaining7_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha2_4_failure_contract_autopsy_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha2_4_failure_contract_autopsy_offline.py`
- **Purpose**：Read-only alpha2.4 autopsy of the frozen eight-case DeepSeek corpus.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha2_4_failure_contract_autopsy_offline.py](../tools/freeze_search_plan_v24_dev_alpha2_4_failure_contract_autopsy_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha2_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha2_offline.py`
- **Purpose**：Freeze alpha2's offline contracts, deterministic V1 replay and provider audit.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha2_offline.py](../tools/freeze_search_plan_v24_dev_alpha2_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha3_1_smoke108_failure_autopsy_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha3_1_smoke108_failure_autopsy_offline.py`
- **Purpose**：Freeze the offline alpha3.1 proposal-level autopsy for case 108.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha3_1_smoke108_failure_autopsy_offline.py](../tools/freeze_search_plan_v24_dev_alpha3_1_smoke108_failure_autopsy_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha3_2_compositional_relation_semantics_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha3_2_compositional_relation_semantics_offline.py`
- **Purpose**：Freeze Search Plan v2.4-dev alpha3.2 deterministic semantics offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha3_2_compositional_relation_semantics_offline.py](../tools/freeze_search_plan_v24_dev_alpha3_2_compositional_relation_semantics_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha3_3_role_scoped_polarity_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha3_3_role_scoped_polarity_offline.py`
- **Purpose**：Freeze the offline alpha3.3 role-scoped polarity replay.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha3_3_role_scoped_polarity_offline.py](../tools/freeze_search_plan_v24_dev_alpha3_3_role_scoped_polarity_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha3_4_retrieval_preregistration_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha3_4_retrieval_preregistration_offline.py`
- **Purpose**：Freeze alpha3.4 development retrospective retrieval policy offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha3_4_retrieval_preregistration_offline.py](../tools/freeze_search_plan_v24_dev_alpha3_4_retrieval_preregistration_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha3_5_zero_hit_serialization_autopsy_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha3_5_zero_hit_serialization_autopsy_offline.py`
- **Purpose**：Freeze the offline alpha3.5 autopsy of the 29 zero-hit PubMed queries.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha3_5_zero_hit_serialization_autopsy_offline.py](../tools/freeze_search_plan_v24_dev_alpha3_5_zero_hit_serialization_autopsy_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha3_6_retrieval_surface_compiler_v2_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha3_6_retrieval_surface_compiler_v2_offline.py`
- **Purpose**：Compile and freeze the offline alpha3.6 retrieval-surface V2 query set.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha3_6_retrieval_surface_compiler_v2_offline.py](../tools/freeze_search_plan_v24_dev_alpha3_6_retrieval_surface_compiler_v2_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha3_7_retrieval_surface_v2_preregistration_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha3_7_retrieval_surface_v2_preregistration_offline.py`
- **Purpose**：Freeze the alpha3.7 Retrieval Surface V2 execution preregistration offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha3_7_retrieval_surface_v2_preregistration_offline.py](../tools/freeze_search_plan_v24_dev_alpha3_7_retrieval_surface_v2_preregistration_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha3_8_conjunctive_rigidity_autopsy_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha3_8_conjunctive_rigidity_autopsy_offline.py`
- **Purpose**：Offline, descriptive audit of the frozen 25-query Retrieval Surface V2 run.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha3_8_conjunctive_rigidity_autopsy_offline.py](../tools/freeze_search_plan_v24_dev_alpha3_8_conjunctive_rigidity_autopsy_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha3_minimal_planner_contract_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha3_minimal_planner_contract_offline.py`
- **Purpose**：Freeze the offline Search Plan v2.4-dev alpha3 Planner V3 architecture.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha3_minimal_planner_contract_offline.py](../tools/freeze_search_plan_v24_dev_alpha3_minimal_planner_contract_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_alpha3_smoke_108_protocol_completion_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_alpha3_smoke_108_protocol_completion_offline.py`
- **Purpose**：Complete the alpha3 case-108 smoke protocol from its frozen one-call output.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_alpha3_smoke_108_protocol_completion_offline.py](../tools/freeze_search_plan_v24_dev_alpha3_smoke_108_protocol_completion_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_frozen_retrospective_retrieval.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_frozen_retrospective_retrieval.py`
- **Purpose**：Normalize the completed alpha3.4 network execution into its final corpus.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_frozen_retrospective_retrieval.py](../tools/freeze_search_plan_v24_dev_frozen_retrospective_retrieval.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_planner_authority_contract_split_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_planner_authority_contract_split_offline.py`
- **Purpose**：Freeze the offline v2.4-dev planner/authority contract split.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_planner_authority_contract_split_offline.py](../tools/freeze_search_plan_v24_dev_planner_authority_contract_split_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_planner_compiler_implementation_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_planner_compiler_implementation_offline.py`
- **Purpose**：Build and freeze the offline v2.4-dev planner/compiler implementation audit.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_planner_compiler_implementation_offline.py](../tools/freeze_search_plan_v24_dev_planner_compiler_implementation_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_proposition_aware_retrieval_architecture_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_proposition_aware_retrieval_architecture_offline.py`
- **Purpose**：Freeze the offline v2.4-dev proposition-aware retrieval architecture contracts.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_proposition_aware_retrieval_architecture_offline.py](../tools/freeze_search_plan_v24_dev_proposition_aware_retrieval_architecture_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_real_planner_generation_v3_failure.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_real_planner_generation_v3_failure.py`
- **Purpose**：Project the sealed v3 planner failure into the protocol-named run directory.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_real_planner_generation_v3_failure.py](../tools/freeze_search_plan_v24_dev_real_planner_generation_v3_failure.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_dev_transport_projection_compatibility_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_dev_transport_projection_compatibility_offline.py`
- **Purpose**：Freeze the offline v2.4 planner transport-projection compatibility amendment.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_dev_transport_projection_compatibility_offline.py](../tools/freeze_search_plan_v24_dev_transport_projection_compatibility_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/freeze_search_plan_v24_structured_output_schema_compatibility_offline.py`

- **Command**：`python tools/freeze_search_plan_v24_structured_output_schema_compatibility_offline.py`
- **Purpose**：Freeze the offline v2.4 Structured Outputs compatibility amendment.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/freeze_search_plan_v24_structured_output_schema_compatibility_offline.py](../tools/freeze_search_plan_v24_structured_output_schema_compatibility_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/generate_core_experimental_observation_integrity_v1.py`

- **Command**：`python tools/generate_core_experimental_observation_integrity_v1.py`
- **Purpose**：Build the full-corpus experimental-core integrity sidecar, entirely offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_core_experimental_observation_integrity_v1.py](../tools/generate_core_experimental_observation_integrity_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/generate_cross_publication_contradiction_replay_trib3_survival_v1.py`

- **Command**：`python tools/generate_cross_publication_contradiction_replay_trib3_survival_v1.py`
- **Purpose**：Generate the TRIB3 survival cross-publication replay from local assets only.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_cross_publication_contradiction_replay_trib3_survival_v1.py](../tools/generate_cross_publication_contradiction_replay_trib3_survival_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/generate_cross_publication_proposition_opportunity_frontier_v1.py`

- **Command**：`python tools/generate_cross_publication_proposition_opportunity_frontier_v1.py`
- **Purpose**：Generate the offline cross-publication proposition opportunity audit.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`p.add_argument("--status", choices=("pending", "completed", "failed"), default="pending")`；`p.add_argument("--" + name.replace("_", "-"), type=int, default=0)`；`p.add_argument("--compileall", choices=("pending", "passed", "failed"), default="pending")`；`p.add_argument("--git-diff-check", choices=("pending", "passed", "failed"), default="pending")`；`p.add_argument("--final-failure-id", action="append", default=[])`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_cross_publication_proposition_opportunity_frontier_v1.py](../tools/generate_cross_publication_proposition_opportunity_frontier_v1.py)；参数行号 50、52、53、54、55
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/generate_experimental_context_asset_integration_v1.py`

- **Command**：`python tools/generate_experimental_context_asset_integration_v1.py`
- **Purpose**：Build the 2026-07-25 experimental-context sidecar run, entirely offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_experimental_context_asset_integration_v1.py](../tools/generate_experimental_context_asset_integration_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/generate_l4b_pair_comparability_semantics_v1.py`

- **Command**：`python tools/generate_l4b_pair_comparability_semantics_v1.py`
- **Purpose**：Generate the read-only L4b V2 replay sidecars for the existing 11 pairs.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--status", choices=["pending", "completed", "failed"], default="pending")`；`parser.add_argument("--focused-pass-count", type=int, default=38)`；`parser.add_argument("--related-pass-count", type=int, default=0)`；`parser.add_argument("--full-pass-count", type=int, default=0)`；`parser.add_argument("--full-subtest-pass-count", type=int, default=0)`；`parser.add_argument("--full-failure-count", type=int, default=0)`；`parser.add_argument("--full-collected-count", type=int, default=0)`；`parser.add_argument("--compileall", choices=["pending", "passed", "failed"], default="pending")`；`parser.add_argument("--git-diff-check", choices=["pending", "passed", "failed"], default="pending")`；`parser.add_argument("--final-failure-id", action="append", default=[])`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_l4b_pair_comparability_semantics_v1.py](../tools/generate_l4b_pair_comparability_semantics_v1.py)；参数行号 118、119、120、121、122、123、124、125、126、127
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/generate_pair_scientific_compatibility_boundary_v1.py`

- **Command**：`python tools/generate_pair_scientific_compatibility_boundary_v1.py`
- **Purpose**：Generate the offline Pair Scientific Compatibility Boundary v1 audit.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--status", choices=("pending", "completed", "failed"), default="pending")`；`parser.add_argument("--focused-pass-count", type=int, default=0)`；`parser.add_argument("--related-pass-count", type=int, default=0)`；`parser.add_argument("--full-pass-count", type=int, default=0)`；`parser.add_argument("--full-subtest-pass-count", type=int, default=0)`；`parser.add_argument("--full-failure-count", type=int, default=0)`；`parser.add_argument("--full-collected-count", type=int, default=0)`；`parser.add_argument("--compileall", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--git-diff-check", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--final-failure-id", action="append", default=[])`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_pair_scientific_compatibility_boundary_v1.py](../tools/generate_pair_scientific_compatibility_boundary_v1.py)；参数行号 135、136、137、138、139、140、141、142、143、144
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/generate_pair_semantic_trigger_coverage_requirement_authority_v1.py`

- **Command**：`python tools/generate_pair_semantic_trigger_coverage_requirement_authority_v1.py`
- **Purpose**：Generate the offline Pair Semantic Trigger / Requirement V3 candidate audit.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--status", choices=("pending", "completed", "failed"), default="pending")`；`parser.add_argument("--focused-pass-count", type=int, default=0)`；`parser.add_argument("--related-pass-count", type=int, default=0)`；`parser.add_argument("--full-pass-count", type=int, default=0)`；`parser.add_argument("--full-subtest-pass-count", type=int, default=0)`；`parser.add_argument("--full-failure-count", type=int, default=0)`；`parser.add_argument("--full-collected-count", type=int, default=0)`；`parser.add_argument("--compileall", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--git-diff-check", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--final-failure-id", action="append", default=[])`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_pair_semantic_trigger_coverage_requirement_authority_v1.py](../tools/generate_pair_semantic_trigger_coverage_requirement_authority_v1.py)；参数行号 155、156、157、158、159、160、161、162、163、164
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/generate_proposition_authority_coverage_decomposition_v1.py`

- **Command**：`python tools/generate_proposition_authority_coverage_decomposition_v1.py`
- **Purpose**：Generate the offline proposition-authority coverage and readiness audit.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--status", choices=("pending", "completed", "failed"), default="pending")`；`parser.add_argument("--focused-pass-count", type=int, default=0)`；`parser.add_argument("--related-pass-count", type=int, default=0)`；`parser.add_argument("--full-pass-count", type=int, default=0)`；`parser.add_argument("--full-subtest-pass-count", type=int, default=0)`；`parser.add_argument("--full-failure-count", type=int, default=0)`；`parser.add_argument("--full-collected-count", type=int, default=0)`；`parser.add_argument("--compileall", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--git-diff-check", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--final-failure-id", action="append", default=[])`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_proposition_authority_coverage_decomposition_v1.py](../tools/generate_proposition_authority_coverage_decomposition_v1.py)；参数行号 62、63、64、65、66、67、68、69、70、71
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/generate_proposition_driven_targeted_expansion_protocol_v1.py`

- **Command**：`python tools/generate_proposition_driven_targeted_expansion_protocol_v1.py`
- **Purpose**：Freeze the proposition-driven expansion protocol without external execution.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--status", choices=("pending", "completed", "failed"), default="pending")`；`parser.add_argument("--" + name.replace("_", "-"), type=int, default=0)`；`parser.add_argument("--compileall", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--git-diff-check", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--final-failure-id", action="append", default=[])`；`parser.add_argument("--transient-failure-id", action="append", default=[])`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_proposition_driven_targeted_expansion_protocol_v1.py](../tools/generate_proposition_driven_targeted_expansion_protocol_v1.py)；参数行号 48、50、51、52、53、54
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/generate_proposition_driven_targeted_network_discovery_smoke_v1.py`

- **Command**：`python tools/generate_proposition_driven_targeted_network_discovery_smoke_v1.py`
- **Purpose**：Execute or replay the bounded, provider-free targeted discovery smoke.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--execute-network", action="store_true")`；`parser.add_argument("--status", choices=("pending", "completed", "failed"), default="pending")`；`parser.add_argument("--" + name.replace("_", "-"), type=int, default=0)`；`parser.add_argument("--compileall", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--git-diff-check", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--final-failure-id", action="append", default=[])`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_proposition_driven_targeted_network_discovery_smoke_v1.py](../tools/generate_proposition_driven_targeted_network_discovery_smoke_v1.py)；参数行号 56、57、59、60、61、62
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/generate_proposition_sufficiency_frontier_closure_v1.py`

- **Command**：`python tools/generate_proposition_sufficiency_frontier_closure_v1.py`
- **Purpose**：Generate the offline 20-observation proposition sufficiency frontier audit.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`p.add_argument("--status", choices=("pending", "completed", "failed"), default="pending")`；`p.add_argument("--" + name.replace("_", "-"), type=int, default=0)`；`p.add_argument("--compileall", choices=("pending", "passed", "failed"), default="pending")`；`p.add_argument("--git-diff-check", choices=("pending", "passed", "failed"), default="pending")`；`p.add_argument("--final-failure-id", action="append", default=[])`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_proposition_sufficiency_frontier_closure_v1.py](../tools/generate_proposition_sufficiency_frontier_closure_v1.py)；参数行号 54、56、57、58、59
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/generate_retrieval_relevance_audit_packaging_v1_offline.py`

- **Command**：`python tools/generate_retrieval_relevance_audit_packaging_v1_offline.py`
- **Purpose**：Generate the offline Retrieval Relevance Audit Packaging v1.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_retrieval_relevance_audit_packaging_v1_offline.py](../tools/generate_retrieval_relevance_audit_packaging_v1_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/generate_scientific_candidate_regeneration_fulltext_opportunity_v1.py`

- **Command**：`python tools/generate_scientific_candidate_regeneration_fulltext_opportunity_v1.py`
- **Purpose**：Generate the offline two-lane scientific candidate regeneration audit.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--status", choices=("pending", "completed", "failed"), default="pending")`；`parser.add_argument("--focused-pass-count", type=int, default=0)`；`parser.add_argument("--related-pass-count", type=int, default=0)`；`parser.add_argument("--full-pass-count", type=int, default=0)`；`parser.add_argument("--full-subtest-pass-count", type=int, default=0)`；`parser.add_argument("--full-failure-count", type=int, default=0)`；`parser.add_argument("--full-collected-count", type=int, default=0)`；`parser.add_argument("--compileall", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--git-diff-check", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--final-failure-id", action="append", default=[])`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_scientific_candidate_regeneration_fulltext_opportunity_v1.py](../tools/generate_scientific_candidate_regeneration_fulltext_opportunity_v1.py)；参数行号 75、76、77、78、79、80、81、82、83、84
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/generate_scientific_entity_identity_authority_v1.py`

- **Command**：`python tools/generate_scientific_entity_identity_authority_v1.py`
- **Purpose**：Generate the Scientific Entity Identity Authority v1 offline sidecars.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`p.add_argument("--status", choices=("pending", "completed", "failed"), default="pending")`；`p.add_argument("--focused-pass-count", type=int, default=0)`；`p.add_argument("--related-pass-count", type=int, default=0)`；`p.add_argument("--full-pass-count", type=int, default=0)`；`p.add_argument("--full-subtest-pass-count", type=int, default=0)`；`p.add_argument("--full-failure-count", type=int, default=0)`；`p.add_argument("--full-collected-count", type=int, default=0)`；`p.add_argument("--compileall", choices=("pending", "passed", "failed"), default="pending")`；`p.add_argument("--git-diff-check", choices=("pending", "passed", "failed"), default="pending")`；`p.add_argument("--final-failure-id", action="append", default=[])`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_scientific_entity_identity_authority_v1.py](../tools/generate_scientific_entity_identity_authority_v1.py)；参数行号 48、49、50、51、52、53、54、55、56、57
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/generate_scientific_proposition_compatibility_strengthening_v1.py`

- **Command**：`python tools/generate_scientific_proposition_compatibility_strengthening_v1.py`
- **Purpose**：Generate the candidate-only Scientific Proposition Compatibility v1 replay.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--status", choices=("pending", "completed", "failed"), default="pending")`；`parser.add_argument("--focused-pass-count", type=int, default=0)`；`parser.add_argument("--related-pass-count", type=int, default=0)`；`parser.add_argument("--full-pass-count", type=int, default=0)`；`parser.add_argument("--full-subtest-pass-count", type=int, default=0)`；`parser.add_argument("--full-failure-count", type=int, default=0)`；`parser.add_argument("--full-collected-count", type=int, default=0)`；`parser.add_argument("--compileall", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--git-diff-check", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--final-failure-id", action="append", default=[])`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_scientific_proposition_compatibility_strengthening_v1.py](../tools/generate_scientific_proposition_compatibility_strengthening_v1.py)；参数行号 83、84、85、86、87、88、89、90、91、92
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/generate_search_plan_v21_high_ambiguity_review_offline.py`

- **Command**：`python tools/generate_search_plan_v21_high_ambiguity_review_offline.py`
- **Purpose**：Generate the proposed Search Plan v2.1 high-ambiguity review packet.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_search_plan_v21_high_ambiguity_review_offline.py](../tools/generate_search_plan_v21_high_ambiguity_review_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/generate_search_plan_v21_scientific_adjudication_integration_offline.py`

- **Command**：`python tools/generate_search_plan_v21_scientific_adjudication_integration_offline.py`
- **Purpose**：Integrate scientific adjudication into proposed Search Plan v2.1 artifacts.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_search_plan_v21_scientific_adjudication_integration_offline.py](../tools/generate_search_plan_v21_scientific_adjudication_integration_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/generate_search_plan_v22_counterfactual_offline.py`

- **Command**：`python tools/generate_search_plan_v22_counterfactual_offline.py`
- **Purpose**：Freeze pre-acquisition gate outputs, then evaluate submitted review overlays.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`ap.add_argument("--output", type=Path, default=DEFAULT_OUT)`；`ap.add_argument("--gate-worker", type=Path)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_search_plan_v22_counterfactual_offline.py](../tools/generate_search_plan_v22_counterfactual_offline.py)；参数行号 387、388
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/generate_search_plan_v2_multicase_stress_test_offline.py`

- **Command**：`python tools/generate_search_plan_v2_multicase_stress_test_offline.py`
- **Purpose**：Generate the 2026-09-06 Search Plan v2 multi-case offline stress test.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_search_plan_v2_multicase_stress_test_offline.py](../tools/generate_search_plan_v2_multicase_stress_test_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/generate_single_source_provider_extraction_smoke_pmc10515557_v1.py`

- **Command**：`python tools/generate_single_source_provider_extraction_smoke_pmc10515557_v1.py`
- **Purpose**：Offline-only completion of the authorized PMC10515557 extraction smoke.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_single_source_provider_extraction_smoke_pmc10515557_v1.py](../tools/generate_single_source_provider_extraction_smoke_pmc10515557_v1.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/generate_trib3_survival_first_qualified_l4_adjudication_v1.py`

- **Command**：`python tools/generate_trib3_survival_first_qualified_l4_adjudication_v1.py`
- **Purpose**：Offline-only first L4 replay for qualified scientific disagreements.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--focused-pass-count", type=int, default=0)`；`parser.add_argument("--related-pass-count", type=int, default=0)`；`parser.add_argument("--full-pass-count", type=int, default=0)`；`parser.add_argument("--full-subtest-pass-count", type=int, default=0)`；`parser.add_argument("--full-failure-count", type=int, default=0)`；`parser.add_argument("--full-collected-count", type=int, default=0)`；`parser.add_argument("--compileall", choices=("pending", "passed", "failed"), default="pending")`；`parser.add_argument("--git-diff-check", choices=("pending", "passed", "failed"), default="pending")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/generate_trib3_survival_first_qualified_l4_adjudication_v1.py](../tools/generate_trib3_survival_first_qualified_l4_adjudication_v1.py)；参数行号 42、43、44、45、46、47、48、49
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/import_retrieval_relevance_adjudication_batch_v1_offline.py`

- **Command**：`python tools/import_retrieval_relevance_adjudication_batch_v1_offline.py`
- **Purpose**：Import user-supplied retrieval adjudications as a read-only packet overlay.
- **Required arguments**：`parser.add_argument("input", type=Path)`
- **Optional arguments**：`parser.add_argument("--batch", type=int, choices=range(1, 6), default=1)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/import_retrieval_relevance_adjudication_batch_v1_offline.py](../tools/import_retrieval_relevance_adjudication_batch_v1_offline.py)；参数行号 146、147
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/import_search_plan_v22_depth180_relevance_adjudication_v1_offline.py`

- **Command**：`python tools/import_search_plan_v22_depth180_relevance_adjudication_v1_offline.py`
- **Purpose**：Import frozen depth-180 judgments and plan a label-blind supplement offline.
- **Required arguments**：`parser.add_argument("input", type=Path)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/import_search_plan_v22_depth180_relevance_adjudication_v1_offline.py](../tools/import_search_plan_v22_depth180_relevance_adjudication_v1_offline.py)；参数行号 94
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/import_search_plan_v22_supplemental_relevance_and_freeze_heldout_budget_v1_offline.py`

- **Command**：`python tools/import_search_plan_v22_supplemental_relevance_and_freeze_heldout_budget_v1_offline.py`
- **Purpose**：Import seven supplemental judgments and freeze the held-out budget offline.
- **Required arguments**：`parser.add_argument("input", type=Path)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/import_search_plan_v22_supplemental_relevance_and_freeze_heldout_budget_v1_offline.py](../tools/import_search_plan_v22_supplemental_relevance_and_freeze_heldout_budget_v1_offline.py)；参数行号 99
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/import_search_plan_v22_tail_relevance_adjudications_v1_offline.py`

- **Command**：`python tools/import_search_plan_v22_tail_relevance_adjudications_v1_offline.py`
- **Purpose**：Import the submitted 15-packet tail relevance adjudication overlay offline.
- **Required arguments**：`parser.add_argument("input", type=Path)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/import_search_plan_v22_tail_relevance_adjudications_v1_offline.py](../tools/import_search_plan_v22_tail_relevance_adjudications_v1_offline.py)；参数行号 89
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/launch_component_probe.py`

- **Command**：`python tools/launch_component_probe.py`
- **Purpose**：Deterministic repository-local component entrypoint. Controller owns all gates.
- **Required arguments**：`parser.add_argument('--controller',required=True)`；`parser.add_argument('--binding',required=True)`；`parser.add_argument('--output',required=True)`；`parser.add_argument('--execute-probe',action='store_true',required=True)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/launch_component_probe.py](../tools/launch_component_probe.py)；参数行号 9、9、10、10
- **Verification method**：实际 --help，exit 0；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_AND_VERIFIED**；存在脚本入口不等于已接入统一用户流程。

### `tools/package_search_plan_v22_depth180_relevance_review_v1_offline.py`

- **Command**：`python tools/package_search_plan_v22_depth180_relevance_review_v1_offline.py`
- **Purpose**：Render the 17 depth-180 tail packets with the frozen review renderer.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/package_search_plan_v22_depth180_relevance_review_v1_offline.py](../tools/package_search_plan_v22_depth180_relevance_review_v1_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/package_search_plan_v22_depth180_supplemental_relevance_review_v1_offline.py`

- **Command**：`python tools/package_search_plan_v22_depth180_supplemental_relevance_review_v1_offline.py`
- **Purpose**：Package seven frozen supplemental acquisitions for neutral review offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/package_search_plan_v22_depth180_supplemental_relevance_review_v1_offline.py](../tools/package_search_plan_v22_depth180_supplemental_relevance_review_v1_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/package_search_plan_v22_tail_relevance_review_v1_offline.py`

- **Command**：`python tools/package_search_plan_v22_tail_relevance_review_v1_offline.py`
- **Purpose**：Render the 15 frozen tail packets with the established review renderer.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/package_search_plan_v22_tail_relevance_review_v1_offline.py](../tools/package_search_plan_v22_tail_relevance_review_v1_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/preflight_search_plan_v22_heldout_v1_network_retrieval_offline.py`

- **Command**：`python tools/preflight_search_plan_v22_heldout_v1_network_retrieval_offline.py`
- **Purpose**：Fail-closed offline preflight for held-out v1 network retrieval.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/preflight_search_plan_v22_heldout_v1_network_retrieval_offline.py](../tools/preflight_search_plan_v22_heldout_v1_network_retrieval_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/probe_entrypoint_smoke.py`

- **Command**：`python tools/probe_entrypoint_smoke.py`
- **Purpose**：Small reusable REAL-subprocess smoke runner, never an in-process import test.
- **Required arguments**：`p.add_argument('--controller',required=True)`；`p.add_argument('--binding',required=True)`；`p.add_argument('--output',required=True)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/probe_entrypoint_smoke.py](../tools/probe_entrypoint_smoke.py)；参数行号 25、25、25
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/replay_pilot_release_candidate.py`

- **Command**：`python tools/replay_pilot_release_candidate.py`
- **Purpose**：Run a frozen, network-disabled SEEN release candidate; never a live pilot.
- **Required arguments**：`parser.add_argument('--manifest',type=Path,required=True)`；`parser.add_argument('--output',type=Path,required=True)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/replay_pilot_release_candidate.py](../tools/replay_pilot_release_candidate.py)；参数行号 37、37
- **Verification method**：实际 --help，exit 1；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；涉及数据库/ledger 或 SQL 相关路径，未执行；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；存在脚本入口不等于已接入统一用户流程。

```text
Traceback (most recent call last):
  File "/home/vincent/project/conflict-oriented-discovery-engine/tools/replay_pilot_release_candidate.py", line 10, in <module>
    from code_engine.orchestration.pilot_budget import ModelBudget
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/orchestration/__init__.py", line 3, in <module>
    from .case_to_atlas import CaseToAtlasOrchestrator, OrchestrationError
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/orchestration/case_to_atlas.py", line 16, in <module>
    from code_engine.fulltext.reasoning_trace import (
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/fulltext/reasoning_trace.py", line 22, in <module>
    from code_engine.integration.atlas_handoff import canonical_json, sha256_file
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/__init__.py", line 4, in <module>
    from .atlas_publish import publish_completed_scientific_run
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/atlas_publish.py", line 20, in <module>
    from code_engine.system_b.system_a_sync import sync_system_a
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/system_a_sync.py", line 13, in <module>
    from sqlalchemy import select
ModuleNotFoundError: No module named 'sqlalchemy'
```

### `tools/replay_unlimited_pilot.py`

- **Command**：`python tools/replay_unlimited_pilot.py`
- **Purpose**：Offline proof of concrete-stage integration; never launches the ten new cases.
- **Required arguments**：`p.add_argument('--manifest',type=Path,required=True)`；`p.add_argument('--output',type=Path,required=True)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/replay_unlimited_pilot.py](../tools/replay_unlimited_pilot.py)；参数行号 25、25
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；涉及数据库/ledger 或 SQL 相关路径，未执行；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_ai_scientific_review_shadow.py`

- **Command**：`python tools/run_ai_scientific_review_shadow.py`
- **Purpose**：Consume explicit hash-bound AI review responses; no inference/API execution.
- **Required arguments**：`parser.add_argument("--packet",type=Path,nargs=2,required=True)`；`parser.add_argument("--review",type=Path,nargs=2,required=True)`；`parser.add_argument("--prompt",type=Path,required=True)`；`parser.add_argument("--output-root",type=Path,required=True)`
- **Optional arguments**：`parser.add_argument("--core",type=Path,nargs=2)`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_ai_scientific_review_shadow.py](../tools/run_ai_scientific_review_shadow.py)；参数行号 11、12、13、14、15
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_bounded_lexical_realization_v2_development_retrieval.py`

- **Command**：`python tools/run_bounded_lexical_realization_v2_development_retrieval.py`
- **Purpose**：Execute the frozen alpha3.12 55-query NCBI-only development run.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--preflight-only", action="store_true")`；`parser.add_argument("--execute-network", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_bounded_lexical_realization_v2_development_retrieval.py](../tools/run_bounded_lexical_realization_v2_development_retrieval.py)；参数行号 247、248
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_constraint_allocation_v1_development_retrieval.py`

- **Command**：`python tools/run_search_constraint_allocation_v1_development_retrieval.py`
- **Purpose**：Execute frozen alpha3.10 NCBI-only development retrieval/acquisition.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--preflight-only", action="store_true")`；`parser.add_argument("--execute-network", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_constraint_allocation_v1_development_retrieval.py](../tools/run_search_constraint_allocation_v1_development_retrieval.py)；参数行号 397、398
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v21_retrieval_calibration_pilot_v1.py`

- **Command**：`python tools/run_search_plan_v21_retrieval_calibration_pilot_v1.py`
- **Purpose**：Execute/replay the frozen eight-case Search Plan v2.1 retrieval pilot.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--freeze", action="store_true")`；`parser.add_argument("--execute-network", action="store_true")`；`parser.add_argument("--replay", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v21_retrieval_calibration_pilot_v1.py](../tools/run_search_plan_v21_retrieval_calibration_pilot_v1.py)；参数行号 65、66、67
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v22_depth180_supplemental_oa_acquisition_v1.py`

- **Command**：`python tools/run_search_plan_v22_depth180_supplemental_oa_acquisition_v1.py`
- **Purpose**：Acquire exactly the seven preselected supplemental PMC fulltexts.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--execute-network", action="store_true")`；`parser.add_argument("--replay", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v22_depth180_supplemental_oa_acquisition_v1.py](../tools/run_search_plan_v22_depth180_supplemental_oa_acquisition_v1.py)；参数行号 205、205
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v22_heldout_v1_network_retrieval.py`

- **Command**：`python tools/run_search_plan_v22_heldout_v1_network_retrieval.py`
- **Purpose**：Execute the explicitly authorized frozen held-out v1 PubMed/PMC retrieval.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--execute-network", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v22_heldout_v1_network_retrieval.py](../tools/run_search_plan_v22_heldout_v1_network_retrieval.py)；参数行号 49
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v22_recall_tail_probe_v1.py`

- **Command**：`python tools/run_search_plan_v22_recall_tail_probe_v1.py`
- **Purpose**：Continue three frozen PubMed searches from depth 60 to at most 120.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--execute-network", action="store_true")`；`parser.add_argument("--replay", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v22_recall_tail_probe_v1.py](../tools/run_search_plan_v22_recall_tail_probe_v1.py)；参数行号 619、620
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v22_recall_tail_probe_v2_depth180.py`

- **Command**：`python tools/run_search_plan_v22_recall_tail_probe_v2_depth180.py`
- **Purpose**：Continue the three frozen v2.2 calibration searches from depth 120 to 180.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--execute-network", action="store_true")`；`parser.add_argument("--replay", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v22_recall_tail_probe_v2_depth180.py](../tools/run_search_plan_v22_recall_tail_probe_v2_depth180.py)；参数行号 549、550
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v23_alpha1_1_biological_unit_refinement_offline.py`

- **Command**：`python tools/run_search_plan_v23_alpha1_1_biological_unit_refinement_offline.py`
- **Purpose**：Run V1_1 pre-acquisition shadow replay and outcome-informed comparison offline.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v23_alpha1_1_biological_unit_refinement_offline.py](../tools/run_search_plan_v23_alpha1_1_biological_unit_refinement_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/run_search_plan_v23_alpha1_biological_unit_shadow_offline.py`

- **Command**：`python tools/run_search_plan_v23_alpha1_biological_unit_shadow_offline.py`
- **Purpose**：Run outcome-blind biological-unit shadow decisions, then retrospective evaluation.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v23_alpha1_biological_unit_shadow_offline.py](../tools/run_search_plan_v23_alpha1_biological_unit_shadow_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/run_search_plan_v23_alpha2_1_functional_relation_refinement_offline.py`

- **Command**：`python tools/run_search_plan_v23_alpha2_1_functional_relation_refinement_offline.py`
- **Purpose**：Freeze alpha2.1 relation decisions, then run retrospective comparisons.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v23_alpha2_1_functional_relation_refinement_offline.py](../tools/run_search_plan_v23_alpha2_1_functional_relation_refinement_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/run_search_plan_v23_alpha2_functional_relation_shadow_offline.py`

- **Command**：`python tools/run_search_plan_v23_alpha2_functional_relation_shadow_offline.py`
- **Purpose**：Freeze alpha2 relation decisions before retrospective development analysis.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v23_alpha2_functional_relation_shadow_offline.py](../tools/run_search_plan_v23_alpha2_functional_relation_shadow_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/run_search_plan_v23_alpha3_endpoint_semantics_shadow_offline.py`

- **Command**：`python tools/run_search_plan_v23_alpha3_endpoint_semantics_shadow_offline.py`
- **Purpose**：Freeze EndpointSemanticsV1 shadow decisions before retrospective analysis.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v23_alpha3_endpoint_semantics_shadow_offline.py](../tools/run_search_plan_v23_alpha3_endpoint_semantics_shadow_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/run_search_plan_v23_alpha4_composite_tierb_shadow_offline.py`

- **Command**：`python tools/run_search_plan_v23_alpha4_composite_tierb_shadow_offline.py`
- **Purpose**：Freeze 1,072 pre-acquisition profiles, then run alpha4 shadow analyses.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v23_alpha4_composite_tierb_shadow_offline.py](../tools/run_search_plan_v23_alpha4_composite_tierb_shadow_offline.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/run_search_plan_v23_beta_2_primary_heldout_v2_network_retrieval.py`

- **Command**：`python tools/run_search_plan_v23_beta_2_primary_heldout_v2_network_retrieval.py`
- **Purpose**：Execute the authorized beta.2 primary held-out-v2 retrieval and acquisition.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--execute-network", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v23_beta_2_primary_heldout_v2_network_retrieval.py](../tools/run_search_plan_v23_beta_2_primary_heldout_v2_network_retrieval.py)；参数行号 109
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v23_beta_2_primary_heldout_v2_pass_a_adjudication.py`

- **Command**：`python tools/run_search_plan_v23_beta_2_primary_heldout_v2_pass_a_adjudication.py`
- **Purpose**：Prepare and freeze the authorized primary held-out-v2 PASS-A adjudication.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`group.add_argument("--prepare", action="store_true")`；`group.add_argument("--finalize", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v23_beta_2_primary_heldout_v2_pass_a_adjudication.py](../tools/run_search_plan_v23_beta_2_primary_heldout_v2_pass_a_adjudication.py)；参数行号 614、615
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v23_beta_2_primary_heldout_v2_pass_b_adjudication.py`

- **Command**：`python tools/run_search_plan_v23_beta_2_primary_heldout_v2_pass_b_adjudication.py`
- **Purpose**：Prepare and freeze the authorized primary held-out-v2 PASS-B adjudication.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`group.add_argument("--prepare", action="store_true")`；`group.add_argument("--finalize", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v23_beta_2_primary_heldout_v2_pass_b_adjudication.py](../tools/run_search_plan_v23_beta_2_primary_heldout_v2_pass_b_adjudication.py)；参数行号 500、501
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v24_dev_alpha2_1_smoke_101.py`

- **Command**：`python tools/run_search_plan_v24_dev_alpha2_1_smoke_101.py`
- **Purpose**：Exactly-one-call DeepSeek Planner V2 development smoke for heldout_v2_101.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 DEEPSEEK_API_KEY；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v24_dev_alpha2_1_smoke_101.py](../tools/run_search_plan_v24_dev_alpha2_1_smoke_101.py)
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**PARTIAL**；固定历史/辅助入口，无通用用户参数。

### `tools/run_search_plan_v24_dev_alpha2_3_deepseek_remaining_7.py`

- **Command**：`python tools/run_search_plan_v24_dev_alpha2_3_deepseek_remaining_7.py`
- **Purpose**：Seven-attempt maximum DeepSeek development generation, with no retrieval.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--execute", action="store_true", help="consume at most seven explicitly authorized calls")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v24_dev_alpha2_3_deepseek_remaining_7.py](../tools/run_search_plan_v24_dev_alpha2_3_deepseek_remaining_7.py)；参数行号 405
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v24_dev_alpha3_2_planner_v3_empirical_remaining7.py`

- **Command**：`python tools/run_search_plan_v24_dev_alpha3_2_planner_v3_empirical_remaining7.py`
- **Purpose**：Seven-call DeepSeek Planner V3 empirical development freeze.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--execute", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v24_dev_alpha3_2_planner_v3_empirical_remaining7.py](../tools/run_search_plan_v24_dev_alpha3_2_planner_v3_empirical_remaining7.py)；参数行号 704
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v24_dev_alpha3_4_development_retrospective_retrieval.py`

- **Command**：`python tools/run_search_plan_v24_dev_alpha3_4_development_retrospective_retrieval.py`
- **Purpose**：Execute the frozen alpha3.4 development retrospective retrieval.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--execute-network", action="store_true")`；`parser.add_argument("--preflight-only", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v24_dev_alpha3_4_development_retrospective_retrieval.py](../tools/run_search_plan_v24_dev_alpha3_4_development_retrospective_retrieval.py)；参数行号 68、69
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v24_dev_alpha3_deepseek_smoke_108.py`

- **Command**：`python tools/run_search_plan_v24_dev_alpha3_deepseek_smoke_108.py`
- **Purpose**：Exactly-one-call DeepSeek Planner V3 development smoke for heldout_v2_108.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--execute", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v24_dev_alpha3_deepseek_smoke_108.py](../tools/run_search_plan_v24_dev_alpha3_deepseek_smoke_108.py)；参数行号 401
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v24_dev_real_planner_generation.py`

- **Command**：`python tools/run_search_plan_v24_dev_real_planner_generation.py`
- **Purpose**：Run exactly eight authorized isolated v2.4-dev planner calls and freeze results.
- **Required arguments**：`execute.add_argument("case_id", choices=CASES)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v24_dev_real_planner_generation.py](../tools/run_search_plan_v24_dev_real_planner_generation.py)；参数行号 1053、1054、1055、1056、1057
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v24_dev_real_planner_generation_v2.py`

- **Command**：`python tools/run_search_plan_v24_dev_real_planner_generation_v2.py`
- **Purpose**：Run the newly authorized v2.4-dev planner generation after schema amendment.
- **Required arguments**：`execute.add_argument("case_id", choices=CASES)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v24_dev_real_planner_generation_v2.py](../tools/run_search_plan_v24_dev_real_planner_generation_v2.py)；参数行号 423、424、425、426、427
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v24_dev_real_planner_generation_v3.py`

- **Command**：`python tools/run_search_plan_v24_dev_real_planner_generation_v3.py`
- **Purpose**：Run eight authorized v2.4-dev planner payload calls after projection freeze.
- **Required arguments**：`execute.add_argument("case_id", choices=CASES)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v24_dev_real_planner_generation_v3.py](../tools/run_search_plan_v24_dev_real_planner_generation_v3.py)；参数行号 868、869、870、871、872
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v24_dev_retrieval_surface_v2_full_retrieval.py`

- **Command**：`python tools/run_search_plan_v24_dev_retrieval_surface_v2_full_retrieval.py`
- **Purpose**：Execute the frozen Retrieval Surface V2 development retrieval.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--execute-network", action="store_true")`；`parser.add_argument("--preflight-only", action="store_true")`；`parser.add_argument("--freeze-terminal-failure", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v24_dev_retrieval_surface_v2_full_retrieval.py](../tools/run_search_plan_v24_dev_retrieval_surface_v2_full_retrieval.py)；参数行号 54、55、56
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志；含覆盖/删除/应用或原子替换相关路径，需核对具体分支。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_search_plan_v24_dev_retrieval_surface_v2_technical_continuation.py`

- **Command**：`python tools/run_search_plan_v24_dev_retrieval_surface_v2_technical_continuation.py`
- **Purpose**：Continue exactly the six incomplete Retrieval Surface V2 queries.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--execute-network", action="store_true")`；`parser.add_argument("--preflight-only", action="store_true")`；`parser.add_argument("--resume-frozen-responses", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_search_plan_v24_dev_retrieval_surface_v2_technical_continuation.py](../tools/run_search_plan_v24_dev_retrieval_surface_v2_technical_continuation.py)；参数行号 41、42、43
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_single_source_provider_extraction_smoke_pmc10515557_v1.py`

- **Command**：`python tools/run_single_source_provider_extraction_smoke_pmc10515557_v1.py`
- **Purpose**：One-shot billing boundary for the authorized PMC10515557 extraction smoke.
- **Required arguments**：未声明参数层必填；通常依赖硬编码历史文件或委托入口
- **Optional arguments**：`parser.add_argument("--prepare", action="store_true")`；`parser.add_argument("--execute-once", action="store_true")`
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_single_source_provider_extraction_smoke_pmc10515557_v1.py](../tools/run_single_source_provider_extraction_smoke_pmc10515557_v1.py)；参数行号 200、200
- **Verification method**：只读源码与 AST 参数登记；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**AVAILABLE_NOT_EXECUTED**；存在脚本入口不等于已接入统一用户流程。

### `tools/run_unlimited_pilot.py`

- **Command**：`python tools/run_unlimited_pilot.py`
- **Purpose**：Run only a hash-bound owner-authorized pilot; no authorization is implicit.
- **Required arguments**：`p.add_argument('--manifest',type=Path,required=True)`；`p.add_argument('--output',type=Path,required=True)`
- **Optional arguments**：无注册选项；不能假设支持 --help
- **Relevant environment variables**：直接读取 未发现固定名称；模型/下载调用还依赖对应 provider/NCBI 配置及显式 manifest 授权，不以此静态列表当作完整配置验证。
- **Source file**：[tools/run_unlimited_pilot.py](../tools/run_unlimited_pilot.py)；参数行号 8、8
- **Verification method**：实际 --help，exit 1；业务未执行。
- **Execution side effects**：存在网络/provider/acquisition 或授权相关路径，执行前必须核对 gate；会创建/写入产物或日志。
- **Availability status**：**PARTIAL**；要求 hash-bound Owner approval、恰好十个 case，且禁止 paper_count_limit；不是单 Case 通用命令。

```text
Traceback (most recent call last):
  File "/home/vincent/project/conflict-oriented-discovery-engine/tools/run_unlimited_pilot.py", line 6, in <module>
    from code_engine.orchestration.pilot_runtime import run_owner_authorized
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/orchestration/__init__.py", line 3, in <module>
    from .case_to_atlas import CaseToAtlasOrchestrator, OrchestrationError
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/orchestration/case_to_atlas.py", line 16, in <module>
    from code_engine.fulltext.reasoning_trace import (
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/fulltext/reasoning_trace.py", line 22, in <module>
    from code_engine.integration.atlas_handoff import canonical_json, sha256_file
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/__init__.py", line 4, in <module>
    from .atlas_publish import publish_completed_scientific_run
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/integration/atlas_publish.py", line 20, in <module>
    from code_engine.system_b.system_a_sync import sync_system_a
  File "/home/vincent/project/conflict-oriented-discovery-engine/src/code_engine/system_b/system_a_sync.py", line 13, in <module>
    from sqlalchemy import select
ModuleNotFoundError: No module named 'sqlalchemy'
```

## 6. Shell 启动脚本

- **Command**：`bash scripts/run_11_fulltext_v5.sh`（本轮不执行）
- **Purpose**：固定十一历史 case 的 PMID/PMCID 修复、全文 bridge/L1、reentry 批次；不是接收自然语言的新 Case。
- **Required arguments**：无；内部固定 CASES 及历史 runs。
- **Optional arguments**：无通用 parser；传 --help 不会阻止业务执行。
- **Relevant environment variables**：source .env；L1_PROVIDER、MODEL_NAME、DEEPSEEK_API_KEY、PYTHONUNBUFFERED，PATH 中 python。
- **Source file**：[scripts/run_11_fulltext_v5.sh](../scripts/run_11_fulltext_v5.sh)
- **Verification method**：只读全文，未执行。
- **Execution side effects**：cd 固定路径、创建 logs、--network --api、--overwrite、多次实际下载及付费；可删既有目标；最后写 status.tsv。
- **Availability status**：PARTIAL（历史批次入口，禁止作为单 case 默认命令）。未发现 PowerShell .ps1。

## 7. 内部科学 API 与缺失命令

| Command / API | Purpose | Required / optional arguments | Relevant environment variables | Source file | Verification method | Execution side effects | Availability status |
|---|---|---|---|---|---|---|---|
| generate_case_package | 生成冻结 case 包 | 以 case_factory parser 为外部契约；不是独立 shell 命令 | L1/NCBI 配置 | src/code_engine/case_factory.py | 阅读调用链 | 配置与计划写入、可选付费 | INTERNAL_API_ONLY |
| PilotCaseExecutor.run | Builder v4、Quality v2、V3 Core 及 provisional 下游 | request + backend/seen/budget；无单 Case 通用 parser | provider/预算 manifest | src/code_engine/orchestration/pilot_case.py | 静态阅读，测试使用 replay/fixture | 科学产物/ledger/model/cache/queue | INTERNAL_API_ONLY |
| ExistingStagesBackend | 现代组件模型与 Core hydration | repository/catalog/pricing/annotations 等构造参数 | provider 显式配置 | src/code_engine/orchestration/pilot_backend.py | 静态阅读 | 可能调用 provider、读取冻结 prompts | INTERNAL_API_ONLY |
| project_quality_accepted_builder_claims | 校验 Builder/Quality 与身份绑定 | document/private identity/request/response hashes 等，见函数签名 | 无独立用户配置 | src/code_engine/construction/builder_quality_bridge.py | 阅读源码/相关测试，未执行 | 产生候选；不授予 core authority | INTERNAL_API_ONLY |
| normalize_reviewable_builder_claims | 下游归一化与桥接 | claims、可选 resolver | resolver 配置 | src/code_engine/construction/builder_quality_bridge_v2.py | 静态读取当前未提交版本 | 不可提升 canonical/conflict 资格 | INTERNAL_API_ONLY |
| assemble_v3 | Experimental Core 组装 | V3/source artifact/source blocks 等，以函数签名为准 | 无专用 CLI 配置 | src/code_engine/extraction_assets/experimental_core/assembly.py | 静态阅读 | Core/缺失信息，非自动科学授权 | INTERNAL_API_ONLY |
| L2.5 / L3 / L4a-b-c | 分层 context、候选与裁决 | offline_split/offline_orchestration 有文件级 parser，见第4节；没有自然语言到 eligible L4 的通用 CLI | 相应合同/registry 配置 | src/code_engine/context_attribution/ | 静态连接审计 | staging；不自动 production handoff | PARTIAL |
| annotation / adjudication | 有认证与 assignment 的人工审核 | UI session、project/item、schema、revision、CSRF | ATLAS_SECRET_KEY、DB URL | src/code_engine/system_b/explorer/explorer_server.py；persistence/services/ | 静态检查及测试阅读；未启动 | DB annotations/audit/adjudication | PARTIAL（HTTP/UI 已实现，当前依赖阻断；无对应正式终端 CLI） |
| candidate linkage draft review | 候选 linkage 试验评审 | authenticated explicit testing fixture DB；无生产开启 CLI | 不增加生产权限 | src/code_engine/system_b/persistence/services/candidate_review_staging.py | 阅读当前源码及 tests/test_atlas_candidate_review_staging.py | 仅测试 staging；不授予 Gold/Core 权限 | PARTIAL |
| research submit --query ... | 一次命令自然语言到现代完整 Case/Owner 审核 | 不存在 | 不适用 | 未发现 | 全入口/接线审计 | 无 | NOT_IMPLEMENTED |
| Case 级成功 OA 全文 <=499 + 独立深处理预算 | 持久去重计数/下载容量管理 | 不存在统一参数；bridge 上限不等于跨重跑成功数约束 | 不适用 | fulltext/stage.py；acquisition/pilot_corpus.py | 静态阅读 | 尚未统一实现 | PARTIAL |
| research status/cancel/cost/backup-all | 统一任务控制、全链费用、全资产备份 | 不存在；各已有阶段/文件查看方式见手册 | 不适用 | 未发现统一入口 | 全入口审计 | 无 | NOT_IMPLEMENTED |

## 8. 审计证据与复现

已安装 distribution：conflict-oriented-discovery-engine 4.0.0a0，entry_points=[]。元数据与 pyproject.toml 一致。读取的相关测试包括 test_case_to_atlas_orchestration（FakeOrchestrator）、test_pilot_unlimited_integration（offline transports）、test_builder_quality_bridge_v2、test_atlas_candidate_review_staging；它们只说明开发者断言的合同和软件连接，未作为正式用户 CLI，且本轮未执行测试。

再次核对帮助时可复制：

```bash
cd /home/vincent/project/conflict-oriented-discovery-engine
conda activate code_env
export PYTHONPATH="$PWD/src"
export PYTHONDONTWRITEBYTECODE=1
python -m code_engine.cli.case_factory --help
python -m code_engine.cli.run --help
python -m code_engine.cli.run_case --help
python -m code_engine.cli.fulltext_bridge_replay --help
python -m code_engine.cli.fulltext_reentry_replay --help
python -m code_engine.cli.fulltext_offline_reproject --help
python -m code_engine.cli.fulltext_projection_handoff_replay --help
# 本轮下列三条失败，不应列为成功入口：
python -m code_engine.cli.run_case_to_atlas --help
python -m code_engine.cli.system_b_serve_knowledge_explorer --help
python -m code_engine.cli.system_b_sync_system_a --help
```

本索引不提供虚构 console command、不执行无 parser 脚本的 --help，也不把内部函数、单元测试或历史回放报告当成完整 Case 成功证据。

## 9. 两个额外校正

`configs/fulltext/relevance_oa_policy.json` 现行 max_scientific_candidate_pool=50、max_fulltext_papers=20。candidate_selection.py 先截断候选池，bridge CLI 的 --fulltext-max-papers 只改变后者，不开放 pool 参数；499 不能自动突破现有候选池，更不能代表 Case 累计成功全文计数。

Atlas 检查/备份不能一概称只读：create_atlas_engine 会 ensure parent/chmod 和设置 WAL PRAGMA；atlas_db_backup 会写源 DB 审计记录。本轮没有运行这些业务动作。
