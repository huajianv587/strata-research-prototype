# 合成数据来源与评测方法（Data Provenance & Evaluation Methodology）

## 1. 数据来源与合成属性声明

本项目使用的全部数据位于 [`data/`](../data/) 目录，均为作者面向本原型专门构造的**合成数据（`SYNTHETIC_DATA_ONLY`）**：

| 文件 | 内容说明 | 记录规模 | 隐私与版权说明 |
| :--- | :--- | ---: | :--- |
| [`data/synthetic_kb_v1.json`](../data/synthetic_kb_v1.json) | 基准快照 `v1`（2025-07-01）：包含合成昆士兰方案 `CTS-9001` 的 9 份政策/附则/SOP（宠物、委员会支出上限、水管漏水维修权责、物业费通知、AGM 通知、地下室 EV 充电、吸烟、紧急抢修授权、建筑保险免赔额）以及合成新南威尔士方案 `SP-4040` 的 1 份短租政策 | 10 条文档 | 纯合成虚构方案与数字，参考公开澳洲物业管理通用术语；零真实业主信息、零真实物业公司记录、非真实法条原文 |
| [`data/synthetic_kb_updates_v2.json`](../data/synthetic_kb_updates_v2.json) | 动态更新批次 `v2`（2026-03-01）：5 条带 `supersedes` 字段的修订条文（宠物审批 21→14 天、EV 充电由禁止改为有条件允许 7kW 负载管理充电桩、阳台漂烟由未明禁改为明确禁止、委员会支出上限 3,000→5,000 AUD 且资本支出大会门槛 10,000→15,000 AUD、紧急抢修授权 1,500→2,500 AUD）以及 2 条互相矛盾的屋顶光伏委员会公告（同属 `conflict_group: CTS-9001-SOLAR-ROOF`） | 7 条更新 | 模拟物业附则修订与治理文件冲突场景 |
| [`data/eval_benchmark.json`](../data/eval_benchmark.json) | 覆盖 6 类研究场景的评测查询与预期判定标准（期望动作、是否 HITL、期望版本引用、必需事实与禁止/过期事实） | 30 条用例 | 人工构造，刻意包含 4 条用于暴露纯词法/规则瓶颈的高难语义用例 |

## 2. 可比较基线设计

为分离各个研究要素的贡献，[`src/strata_proto/baselines.py`](../src/strata_proto/baselines.py) 实现了三个递进的确定性基线：

1. **`baseline_a_static_keyword`**：仅使用静态 `v1` 知识库、无作用域隔离、无结构化引用、无拒答/无升级的简单关键词重叠应答器（模拟极简静态问答脚本）。
2. **`baseline_b_static_bm25_cited`**：仅使用静态 `v1` 知识库，但具备与原型相同的作用域过滤、BM25 检索、引用输出与低分拒答门槛；用于做**动态知识更新**与 **HITL 治理**的对照消融。
3. **`baseline_c_dynamic_full_context`**：使用动态 `v2` 知识库与完整 HITL 校验，但每次查询都将全部活跃文档拼接进上下文且不启用缓存；用于做**资源效率（上下文占用与缓存）**的对照消融。
4. **`dynamic_hitl_tiered_prototype`**：完整原型（动态版本替代 + 冲突检测 + 多角色分工 + 证据门槛拒答 + HITL 审核队列 + 紧凑 `top_k` + 修订号绑定 Tier-0 缓存）。

## 3. 评测指标定义与非独立持出测试披露

> **重要方法学披露**：[`data/eval_benchmark.json`](../data/eval_benchmark.json) 在原型调试阶段曾被查看并执行过两处评分规则修正（详见下述），且部分通用检索/校验阈值是在分析首轮运行误差后确定的。因此该基准属于**开发调试合成评估集（development benchmark）**，**不能作为独立持出测试集（NOT an independent held-out test set）**。
>
> **对 `eval_benchmark.json` 的两处修改记录**：
> 1. `ABS-01`：`forbidden_facts` 从 `["degrees", "26", "28"]` 修正为 `["degrees", "26°", "28°", "26 c", "28 c"]`，以消除纯数字 `"26"` 与日期 `"2026-02-20"` 子串冲突造成的误判。
> 2. `EDGE-03`：`forbidden_facts` 从 `["1,500"]` 修正为 `["up to AUD 1,500"]`，因为 `QLD-SOP-EMERGENCY-WORK@v2` 正文括号内包含历史对照说明 `"(increased from AUD 1,500)"`，原规则会误伤正确的 `v2` 引用；修改后与 `DYN-05` 口径统一。
>
> 上述修改未触及任何未通过用例（`EDGE-01`、`EDGE-02`、`EDGE-04` 仍完整保留为失败案例）。

单条用例仅当以下 4 项同时满足时记为 `passed = True`：
1. **Action Match**：实际动作（`answer` / `abstain` / `escalate`）等于预期动作；
2. **HITL Match**：`requires_hitl` 与预期一致；
3. **Citation Match**：所有预期 `doc_id@vX` 均出现在输出引用中（若预期无引用如拒答/纯法律越界，则引用必须为空）；
4. **Fact Grounding Pass**：回复文本包含全部 `required_facts` 且不包含任何 `forbidden_facts`（如已被替代的过期 `v1` 金额或天数）。

辅助汇总指标包括：
- `unsupported_answer_rate`：在全部应拒答用例（`missing_evidence_abstain` + `cross_jurisdiction_scope`，共 8 条）中错误给出 `answer` 的比例；
- `stale_v1_violations_on_v2_cases`：在 6 条 `dynamic_update_v2` 用例中引用了 `v1` 文档或出现过期 `v1` 事实的次数；
- 资源效率代理：`mean_context_chars`、`mean_estimated_token_proxy`（约 `chars // 4`）、`mean_docs_scanned`、`mean_latency_ms` 以及重放 12 条常规查询的 Tier-0 缓存命中率。

## 4. 真实评测结果与逐条误差分析

完整机器生成结果见 [`results/evaluation_report.md`](../results/evaluation_report.md)。

- **对比静态基线（RQ1 & RQ2）**：原型总体通过率 `27/30 (90.0%)`，显著高于 `baseline_a` (`0.0%`) 与 `baseline_b` (`46.7%`)；在动态更新（`6/6` vs `0/6`）、过期违规（`0` vs `6`）与冲突/高风险 HITL 升级（`6/6` vs `0/6`）上体现出清晰机制优势。
- **对比全量上下文基线（RQ3）**：原型与 `baseline_c` 准确率持平（均为 `27/30`），但平均上下文字符数从 `4362.0` 降至 `342.0`（降低 **92.2%**），并在重复查询场景通过修订号缓存实现 `12/12` 命中且在 `v1 -> v2` 更新后自动失效。
- **诚实失败案例分析（3 条失败 + 1 条推理边界）**：
  - `EDGE-01`（`golden retriever / board`）与 `EDGE-02`（`cigarette fumes / outdoor terrace / offence`）：因缺少语义向量检索或领域同义词泛化，BM25 覆盖率低于阈值而安全拒答。这说明当业主使用口语或具体子类别词汇时，纯词法检索存在显著召回瓶颈。
  - `EDGE-04`（`Tesla / shared garage power socket / do NOT need`）：同时考验实体识别（Tesla → EV）与否定前提反驳；确定性词法系统既召回不足，也缺乏蕴含判别能力。
  - `EDGE-03`（`AUD 2,100` 抢修费 vs `AUD 2,500` 上限）：虽然成功跨文档召回两条正确依据并通过字符串事实核查，但确定性模板只输出原文片段，并未真正算出“2,100 ≤ 2,500 因此无需主席签字”的综合结论。
