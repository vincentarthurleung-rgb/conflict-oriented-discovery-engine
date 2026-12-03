# 全量文献模式与自然语言验收

新建任务默认 `exhaustive`，默认科研模式 `machine-reviewed-v1`。下载、深处理和比较不再按 499、20、100 截断。批大小控制资源；当前串行执行每篇论文以隔离失败。`--coverage-mode bounded` 保留旧限额；显式使用旧容量参数也选择 bounded 兼容入口。显式 exhaustive 与容量参数不能混用。历史请求缺少 coverage_mode 时仍是 bounded，恢复不会升级旧合同或预算。

```bash
export PYTHONPATH="$PWD:$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
.venv-research313/bin/code-research run \
  --case-id QUERCETIN_HEPG2_EXHAUSTIVE_20261201 \
  --query '槲皮素对 HepG2 细胞活力有什么影响？不同剂量和处理时间下，研究结果是否一致？' \
  --coverage-mode exhaustive --batch-size 20 \
  --execution-profile machine-reviewed-v1 \
  --source-cache-root research_runs/QUERCETIN_HEPG2_EXHAUSTIVE_REFERENCE_20261201/sources \
  --reference-inventory research_runs/QUERCETIN_HEPG2_EXHAUSTIVE_REFERENCE_20261201 \
  --execution-config research_runs/exhaustive_budget_proposal_20261201/budget-200.json \
  --model-budget-usd 200 --api --network
```

以上命令需要另行批准的新配置，不能借用 `SYSTEMA_MACHINE_ACCEPTANCE_20261130` 的配置、审批或账本。配置准备不授权支出。正式发送前校验凭据、模型清单和当前峰值价格；校验失败时还没有模型预留或发送。价格按峰值、缓存未命中计保守费用；供应商实际折扣账单可能更低。

从仓库根目录执行，并在进程环境中提供 `DEEPSEEK_API_KEY`。保留上述 `PYTHONPATH`：冻结的获取传输依赖仓库内 `scripts` 命名空间，仅安装 `src` 包不足以加载它。恢复使用相同环境执行 `code-research resume --case-id <原 Case>`，继续使用原累计账本。

## 持久化与科学边界

`exhaustive_corpora/<检索计划指纹>/corpus.sqlite` 保存新全量计划的检索分页、去重、元数据和获取状态；旧版 `exhaustive_corpus.sqlite` 保留历史。`primary-scope-v2` 保留自主语义输入中的主要研究实体，使用模型给出的别名及通用分隔符、细胞系索引后缀变体；这些检索展开不授予实体规范身份。宽检索不添加疾病背景、biology、剂量、时间或检测方法限制。明确相关及信息不足的候选均进入获取流程；不因标题未出现某个词就排除。无可验证 PMC/DOI 的记录明确记为当前适配器不支持；不据此推断论文无全文。现有来源身份、纠正关系、许可证、正文及构建证据门控继续执行。

恢复旧版全量规划时，重新生成当前规划合同，保留旧计划与旧候选库，新计划和科研输入按版本绑定；相同规划请求可复用已核账的原始响应。已核账但无法解析的规划 JSON 最多消耗配置允许的剩余尝试次数，逐次保留原始响应；未知发送仍阻断重发，恢复不会获得额外尝试或重置费用。

`exhaustive/<版本指纹>/queue.sqlite` 保存论文、窗口阶段和比较工作。取消和预算停止保留工作。已知失败单独记录并允许其他论文推进。进程遗留租约恢复到待处理；模型未知发送由同一个 Case 成本账本继续阻断，不因恢复、换批或换运行重置。确定的无候选窗口可标记不适用，不能据此声称没有相关实验。

论文批次保留原生记录及文件哈希。跨批次装载重算 Core 准备和实体/语义规则，并验证 A 签发的来源、版本、Core 与 Context 凭据。序列化的通过标记、已保存的资格字段和 B 的评分均不能授予权限。审核分歧与缺证据继续进入 A 待审清单。

比较队列按通过原门控的规范命题及测量维度分组，再枚举不同论文来源，不限前 100 对。活力、增殖、凋亡分别分组；分组不替代 B4、独立来源、命题对齐或后续 L4 门控。剂量、时间和 Context 不作为批次划分条件，因此可跨剂量、时间与批次比较。尚未获准的记录明确列出比较资格阻断原因。

新机器批次采用 `case_stages_v8`，总任务采用 `exhaustive_research_v1`。提取批次和比较批次分别记阶段执行；提取批次不会声称完成比较。所有正式判断继续使用实际双路审核、Core/Context、L4 与发布器。默认 V3；V2 仍需显式配置为候选路径。

## 参考清点与验收

参考查询仅估算规模、检查自主检索遗漏。参考 IDs 不能进入正式检索计划，旧提取也不作为新任务输入。仅在自主检索选中相同身份后，才通过原获取控制器验证并复用物理全文缓存；离线缓存不能接入真实任务。

```bash
.venv-research313/bin/python -B -m code_engine.research.reference_inventory \
  --output research_runs/QUERCETIN_HEPG2_EXHAUSTIVE_REFERENCE_20261201
.venv-research313/bin/python -B -m code_engine.research.reference_audit \
  --root research_runs/QUERCETIN_HEPG2_EXHAUSTIVE_REFERENCE_20261201
.venv-research313/bin/python -B -m code_engine.research.exhaustive_estimate \
  --reference research_runs/QUERCETIN_HEPG2_EXHAUSTIVE_REFERENCE_20261201 \
  --output research_runs/exhaustive_budget_proposal_20261201
```

报告分别列检索、去重、获取、全文排除、完成、失败、待处理、原生记录、正式准入、比较、L4 和发布。剂量与时间只统计实际绑定证据中的字面支持，缺失单列；不把这些统计当作人工准确率。耗时为各已保存阶段实际墙钟时间，费用与发送数来自累计账本。自主与参考检索的重合及遗漏单列，参考集合不是相关性金标。

工程验收覆盖 505 个下载账目、21 篇通过真实统一流水线的合成来源、120 对实际准入/B4 原生候选、153 对持久化候选、跨批次真实 Core/L4/发布、重复发布、取消恢复及未知费用。外部字节为测试替身，不能作为真实科研结果。真实模型调用、科学准入和正式发布必须单独验收；零冲突允许，未经过的正式路径不能标为通过。

真实参考清点还发现并修复了历史 PubMed 解析器扫描参考文献 ArticleId、覆盖本论文 DOI/PMCID 的问题。现在只读取主论文 PubmedData/ArticleIdList，并检查主 PMID 与请求一致；冲突标识保留失败。错误清点目录保留 `INVALIDATED.json`，重新解析使用同一批官方 XML 和冻结参考 IDs，不修改原验收账本。
