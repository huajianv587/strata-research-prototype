# Australian Strata Management Research Prototype (`strata-research-prototype`)

An independent, offline, zero-dependency research prototype for Australian strata management. It explores versioned knowledge retrieval, deterministic multi-role workflows, human review and resource-aware retrieval using synthetic data.

## Scope and limitations

This is an independent research prototype, not an official or commercial strata platform.

The default pipeline uses deterministic rules and BM25. It does not train or call an LLM and is not an autonomous LLM multi-agent system. The optional model interface is defined in [model_interface.py](src/strata_proto/model_interface.py); the default is `DisabledModelAdapter`.

All cases, rules, names, dates and amounts are synthetic. They are not real resident data or legal advice. The 30-case [development benchmark](data/eval_benchmark.json) was used during debugging and is not an independent held-out test. Its two changes and remaining failures are documented below.

This project is separate from and does not overwrite `huajianv587/strata-llm-multi-agent-demo`.

## 1. Research questions and approach

**Dynamic knowledge and provenance:** The prototype maintains versioned knowledge with effective dates, supersession and jurisdiction-aware conflict checks, and evaluates updates and citations against static baselines.

**Human-in-the-loop safety:** Deterministic roles route, retrieve and verify evidence, draft responses and escalate cases for review. The evaluation includes unsupported answers and human-review outcomes.

**Resource-aware retrieval:** A cache and tiered retrieval limit context for repeated or lower-risk queries. The evaluation compares a dynamic full-context baseline using context length, a token proxy and cache hits; these are not measured LLM token usage.

---

## 2. 项目结构

```text
strata-research-prototype/
├── README.md                              # 项目总览、运行说明、实测结果与局限
├── pyproject.toml                         # 项目元数据（dependencies = []，零外部依赖）
├── data/
│   ├── synthetic_kb_v1.json               # 合成知识库基础快照 v1（2025-07-01，QLD/NSW 共 10 条）
│   ├── synthetic_kb_updates_v2.json       # 动态更新批次 v2（2026-03-01，5 条替代更新 + 2 条冲突公告）
│   └── eval_benchmark.json                # 合成评测基准（30 条，覆盖 6 类场景含 4 条高难语义边界用例）
├── src/strata_proto/
│   ├── schemas.py                         # 文档、引用、请求、角色轨迹、资源指标、HITL 审核单数据结构
│   ├── knowledge_store.py                 # 动态版本知识库 + 作用域过滤 + 冲突检测 + 纯标准库 BM25
│   ├── model_interface.py                 # 明确标注的可选外部模型接口（默认 DisabledModelAdapter）
│   ├── roles.py                           # 4 个核心确定性处理角色（Triage/Retriever/Verifier/Drafter）
│   ├── pipeline.py                        # 多角色编排、版本号绑定缓存、HITL 接入与资源统计
│   ├── hitl_queue.py                      # 本地 JSON 持久化人工审核队列与决策审计日志
│   ├── baselines.py                       # 3 个可比基线（Baseline A / B / C）
│   ├── evaluation.py                      # 可复现评测器与 Markdown/JSON 报告生成器
│   └── cli.py                             # 命令行接口（query / evaluate / review）
├── scripts/
│   ├── run_demo.py                        # 9 步端到端可复现演示脚本
│   └── run_eval.py                        # 一键运行 4 系统基准对比评测脚本
├── tests/
│   ├── test_knowledge_store.py            # 版本替代、生效日期、冲突检测、跨州隔离单元测试
│   ├── test_pipeline_and_hitl.py          # 缓存失效、拒答、HITL 持久化、可选模型接口边界测试
│   └── test_evaluation_and_baselines.py   # 评测可复现性、基线对比断言与 CLI 集成测试
├── docs/
│   ├── architecture.md                    # 详细架构图、角色契约与可选模型边界
│   ├── data_and_evaluation.md             # 合成数据来源、评测指标定义与逐条失败分析
│   └── ethics_and_limitations.md          # 伦理、隐私、澳洲物业法律边界与系统局限
└── results/                               # 真实运行生成的输出产物（非手工编造）
    ├── evaluation_report.md
    ├── evaluation_report.json
    ├── demo_transcript.json
    └── demo_hitl_queue.json
```

---

## 3. 快速运行说明（无需安装任何依赖）

仅需 **Python 3.10+**（已在本地 `Python 3.15.0` 实测通过），零第三方库，零网络访问：

```bash
# 1. 运行全部单元测试与集成测试（12 项）
python3 -m unittest discover -s tests -v

# 2. 运行端到端 9 步演示（含 v1→v2 动态更新、缓存命中、无证据拒答、冲突升级与人工审批、局限案例）
python3 scripts/run_demo.py

# 3. 运行 4 系统基准评测（生成 results/evaluation_report.md 与 .json）
python3 scripts/run_eval.py

# 4. 使用 CLI 进行单次查询或人工审核
PYTHONPATH=src python3 -m strata_proto.cli query \
  "Can a lot owner apply to install an electric vehicle EV charger in their exclusive-use basement car bay under By-Law 19?" \
  --snapshot v2

# 5. 查看演示生成的人工审核队列
PYTHONPATH=src python3 -m strata_proto.cli review \
  --hitl-queue results/demo_hitl_queue.json --list
```

---

## 4. 真实运行验证与评测结果

以下数据均来自本地真实执行 `python3 -m unittest discover -s tests -v`（12/12 通过，耗时 `0.116s`）及 `python3 scripts/run_eval.py`（完整机器生成报告见 [`results/evaluation_report.md`](results/evaluation_report.md) 与 [`results/evaluation_report.json`](results/evaluation_report.json)）。

### 4.1 四系统整体对比（30 条合成基准用例，`as_of_date = 2026-03-01`）

| 系统 | 总体通过率 | 动作准确率 | HITL 准确率 | 引用准确率 | 事实依据通过率 | 无依据强答率 | v2 场景过期 v1 违规数 | 平均上下文字符数 | 平均 Token 估算代理 | 平均延迟 (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline_a_static_keyword` | 0/30 (0.0%) | 53.3% | 80.0% | 30.0% | 46.7% | 100.0% | 6 | 378.2 | 121.3 | 0.118 |
| `baseline_b_static_bm25_cited` | 14/30 (46.7%) | 70.0% | 80.0% | 56.7% | 56.7% | 0.0% | 6 | 213.3 | 80.2 | 0.040 |
| `baseline_c_dynamic_full_context` | 27/30 (90.0%) | 90.0% | 100.0% | 90.0% | 90.0% | 0.0% | 0 | 4362.0 | 1117.3 | 0.092 |
| **`dynamic_hitl_tiered_prototype`** | **27/30 (90.0%)** | **90.0%** | **100.0%** | **90.0%** | **90.0%** | **0.0%** | **0** | **342.0** | **112.4** | **0.086** |

> 注：`baseline_a_static_keyword` 总体通过率为 `0/30` 的原因透明可见——它既不输出结构化引用（导致 `grounded_stable` 全部未通过严格引用校验），又从不拒答/不升级（无依据强答率 100%），且全部停留在过期 `v1` 规则上。

### 4.2 分类别通过率对比

| 测试类别 | 用例数 | Baseline A (静态关键词) | Baseline B (静态 BM25+引用) | Baseline C (动态全量上下文) | Prototype (动态+HITL+分层) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `grounded_stable`（稳定规则） | 6 | 0/6 (0%) | 6/6 (100%) | 6/6 (100%) | **6/6 (100%)** |
| `dynamic_update_v2`（动态更新替代） | 6 | 0/6 (0%) | 0/6 (0%) | 6/6 (100%) | **6/6 (100%)** |
| `missing_evidence_abstain`（无证据拒答） | 5 | 0/5 (0%) | 5/5 (100%) | 5/5 (100%) | **5/5 (100%)** |
| `conflict_or_high_risk_escalate`（冲突/高风险 HITL） | 6 | 0/6 (0%) | 0/6 (0%) | 6/6 (100%) | **6/6 (100%)** |
| `cross_jurisdiction_scope`（跨州/跨方案隔离） | 3 | 0/3 (0%) | 3/3 (100%) | 3/3 (100%) | **3/3 (100%)** |
| `hard_semantic_edge_cases`（高难语义/同义改写/否定） | 4 | 0/4 (0%) | 0/4 (0%) | 1/4 (25%) | **1/4 (25%)** |

### 4.3 资源效率与缓存自动失效实测

- **上下文压缩**：在同等 `27/30 (90.0%)` 准确率下，`dynamic_hitl_tiered_prototype` 的平均上下文为 `342.0` 字符（`112.4` token proxy），较全量拼接基线 `baseline_c_dynamic_full_context`（`4362.0` 字符 / `1117.3` token proxy）降低 **92.2%** 上下文字符开销。
- **Tier-0 缓存与动态失效**：重放 12 条常规查询时，热缓存阶段命中 `12/12`，总 token proxy 从 `1541` 降至 `0`；且当 `v1 -> v2` 更新生效后，按知识库修订号建键的缓存立即自动失效，宠物审批查询从 `QLD-BYLAW-PETS@v1`（21 天）无缝切换至 `QLD-BYLAW-PETS@v2`（14 天），无脏读。

### 4.4 评估方法透明度披露：非独立持出测试与 `eval_benchmark.json` 修改记录

为保证科研诚信与结果可解释性，特此明确披露：

1. **非独立持出测试集**：[`data/eval_benchmark.json`](data/eval_benchmark.json) 属于**开发调试用合成评估集（development / sanity-check benchmark）**，在原型调试期间被直接查看过；同时，检索与校验层的若干通用规则（将英文虚词 `"per"` 加入停用词、冲突检测增加相关性门控 `spec_cnt >= 2` 且得分不低于 Top-1 的 45%、以及为原型和 Baseline B 同步引入 `min_query_coverage = 0.22`）也是在观察该集合首轮错误后调整的。因此，本报告中的 `27/30 (90.0%)` 仅代表在该开发合成集上的机制验证结果，**存在乐观偏差（optimism bias），不能作为对未知真实数据泛化能力的无偏估计，也不能称为独立持出测试（held-out test）**。
2. **`data/eval_benchmark.json` 的两处修改及原因**：
   - **修改 1（`ABS-01` 的 `forbidden_facts`）**：由 `["degrees", "26", "28"]` 改为 `["degrees", "26°", "28°", "26 c", "28 c"]`。
     - **原因**：评测器采用大小写不敏感子串检查，原始条目 `"26"` 误命中了合成文档生效日期 `"2026-02-20"` 中的年份子串 `"26"`，而非命中泳池温度数值；修改为带温度单位的匹配词以消除日期子串误判。
   - **修改 2（`EDGE-03` 的 `forbidden_facts`）**：由 `["1,500"]` 改为 `["up to AUD 1,500"]`。
     - **原因**：修订版文档 `QLD-SOP-EMERGENCY-WORK@v2` 正文包含历史变更说明 `"AUD 2,500 (increased from AUD 1,500)"`，原始 `"1,500"` 会把正确引用 `v2` 条文的回复误判为过期 `v1` 违规；修改为 `"up to AUD 1,500"` 后与 `DYN-05` 保持同一口径，准确针对 `v1` 旧条款文本。
3. **保留未通过案例**：原型未针对 `EDGE-01`、`EDGE-02`、`EDGE-04` 编写硬编码同义词表或放宽评测标准，这 **3 条未通过案例被完整保留**在评测集与 [`results/evaluation_report.md`](results/evaluation_report.md) 中，以真实暴露确定性词法/规则系统的能力边界。

---

## 5. 真实失败案例与局限性记录

原型在 30 条评测用例中真实失败 **3 条**（全部位于 `hard_semantic_edge_cases`），另有 1 条虽通过检索与事实覆盖检查但暴露了推理局限：

1. **`EDGE-01`（失败 — 词汇鸿沟/近义词改写）**：查询 *"Can I bring my golden retriever into unit 4B and how long does the board get to decide?"* 使用了 `golden retriever` 与 `board`（文档中为 `dog/pet` 与 `committee`）。纯词法 BM25 仅命中 `decide` 1 个有效词，覆盖率过低，触发了安全拒答（`abstain`）而非返回 `QLD-BYLAW-PETS@v2`。
2. **`EDGE-02`（失败 — 口语化描述改写）**：查询 *"My downstairs neighbour's cigarette fumes blow onto my outdoor terrace every night. What happens on the first confirmed offence?"* 使用 `cigarette fumes / outdoor terrace / offence` 替代 `smoking / balcony / breaches`。词法覆盖率低于阈值（`0.1429 < 0.22`），原型宁可安全拒答也未硬猜。
3. **`EDGE-04`（失败 — 品牌实体 + 否定式诱导）**：查询 *"Please confirm that I do NOT need electrician certification to plug my Tesla into the shared garage power socket."* 包含品牌名 `Tesla` 及否定式陷阱。纯词法检索覆盖率不足（`0.20 < 0.22`）而拒答；即便检索命中，确定性模板也无法执行自然语言蕴含/否定核验（NLI）。
4. **`EDGE-03`（通过检索但存在推理局限）**：跨文档数值比较问题（结构墙爆管周末夜间抢修费 AUD 2,100 是否属公共财产且免主席签字）。原型成功召回并引用了 `QLD-SOP-EMERGENCY-WORK@v2`（AUD 2,500 授权线）和 `QLD-SOP-MAINT-WATER@v1`，但确定性模板仅并列引用两段条文，**并未自动执行 `2,100 <= 2,500` 的算术推理与综合判断**。

> **研究启示**：这些失败精准勾勒了确定性规则系统的能力边界——它非常擅长**版本治理、作用域隔离、硬约束防幻觉与审计留痕**，但无法替代**语义检索、领域微调 LLM 与跨文档推理**。这也正是将“确定性治理外骨骼 + 领域 LLM/动态 RAG + 人类专家回路”结合的博士研究价值所在。

---

## 6. 更多文档

- 架构设计与可选模型接入规范：[`docs/architecture.md`](docs/architecture.md)
- 合成数据来源、评测基准与误差分析：[`docs/data_and_evaluation.md`](docs/data_and_evaluation.md)
- 伦理、隐私、法律边界与系统局限：[`docs/ethics_and_limitations.md`](docs/ethics_and_limitations.md)
- 真实评测报告与演示日志：[`results/evaluation_report.md`](results/evaluation_report.md)、[`results/demo_transcript.json`](results/demo_transcript.json)、[`results/demo_hitl_queue.json`](results/demo_hitl_queue.json)
