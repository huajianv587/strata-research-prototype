# 系统架构与模块设计（Architecture）

> **实现性质声明**：本原型当前默认以**纯确定性规则 + 纯标准库 BM25 词法检索**运行，不内置大语言模型（LLM），也不宣称实现自主 LLM 多智能体协作。文中“多角色（Multi-Role）”指**职责解耦的确定性处理阶段与人机审核流转机制**。

## 1. 总体数据流

```mermaid
flowchart TD
    U["用户/业主/物业经理请求 (QueryRequest)"] --> C{"Tier-0 修订号绑定缓存<br/>(kb_revision + scope + query)"}
    C -- "命中 (仅非 HITL 常规结果)" --> OUT["WorkflowResult (TIER_0_CACHE, 0 检索开销)"]
    C -- "未命中" --> R1["Stage 1: TriageRouterRole<br/>(规则意图分类 / 风险标记 / 金额提取 / top_k 预算)"]
    R1 --> R2["Stage 2: EvidenceRetrieverRole<br/>(DynamicKnowledgeStore: 版本替代 + 生效日 + 州/方案隔离 + 冲突检测)"]
    R2 --> R3["Stage 3: ComplianceVerifierRole<br/>(证据覆盖率门槛 / 冲突阻断 / 法律与高风险 HITL 闸门)"]
    R3 --> D{"决策分支"}
    D -- "abstain (无足够证据或作用域不匹配)" --> R4A["Stage 4: ActionDrafterRole<br/>生成结构化拒答与转人工指引"]
    D -- "escalate (法律咨询 / 冲突条文 / 高风险审批)" --> R4E["Stage 4: ActionDrafterRole<br/>生成升级简报 + 引用清单"] --> R5["Stage 5: HumanReviewGateRole<br/>写入 HITLReviewQueue 审核单 (pending_review)"]
    D -- "answer (证据通过校验)" --> M{"可选模型接口<br/>OptionalModelAdapter"}
    M -- "默认关闭 (DisabledModelAdapter)" --> R4D["Stage 4: 确定性引用模板起草"]
    M -- "用户显式接入外部模型" --> R4M["仅基于已校验引用进行受限生成"]
    R4A --> OUT2["WorkflowResult + RoleTrace + ResourceMetrics"]
    R5 --> OUT2
    R4D --> OUT2
    R4M --> OUT2
```

## 2. 核心模块职责

1. **动态版本知识库（[`src/strata_proto/knowledge_store.py`](../src/strata_proto/knowledge_store.py)）**
   - 每条文档拥有全局唯一版本标识 `doc_id@vX`、`jurisdiction`（如 `QLD`/`NSW`）、`scheme_id`（如 `CTS-9001`/`SP-4040`）、`effective_date`、`supersedes` 与可选 `conflict_group`。
   - `apply_update_file()` 支持在运行期增量接入更新批次（如 `v1 -> v2`），自动维护替代链并递增 `store.revision`，从而自动使旧版本缓存失效。
   - 冲突检测采用主题相关性门控（要求命中文档具备 `specific_overlap >= 2` 且得分不低于 Top-1 得分的 45%），避免单个无关高频词误触发冲突升级。

2. **多角色确定性工作流（[`src/strata_proto/roles.py`](../src/strata_proto/roles.py) & [`src/strata_proto/pipeline.py`](../src/strata_proto/pipeline.py)）**
   - `TriageRouterRole`（`deterministic_rule_classifier`）：基于正则与领域词表识别意图（维修/附则/财务/治理/保险/法律争议）、风险信号（诉讼/QCAT 仲裁、正式违约通知、困难豁免、超额支出审批、保险免赔额争议）与金额，并动态决定检索预算（`top_k=2` 或复杂请求 `top_k=3`）。
   - `EvidenceRetrieverRole`（`deterministic_bm25_lexical_retrieval`）：在严格的 `(jurisdiction, scheme_id, as_of_date)` 作用域内执行纯标准库 BM25 检索，返回结构化 `Citation` 列表及替代说明。
   - `ComplianceVerifierRole`（`deterministic_policy_gate`）：按优先级依次执行 5 道安全闸门：
     1. 法律咨询/仲裁争议直接升级（`LEGAL_ADVICE_OUT_OF_SCOPE`）；
     2. 作用域无文档直接拒答（`JURISDICTION_OR_SCHEME_OUT_OF_SCOPE`）；
     3. 活跃冲突文档组强制升级人工（`CONFLICTING_ACTIVE_EVIDENCE`）；
     4. 高风险业务动作强制进入人工审核队列（`HITL_REQUIRED_*`）；
     5. 证据充分性门槛检查（`top_score >= 2.0`、`top_specific_overlap >= 2`、`top_query_coverage >= 0.22`），不足则拒答（`INSUFFICIENT_GROUNDED_EVIDENCE`）。
   - `ActionDrafterRole`（`deterministic_template_drafter`）：生成带行内 `[doc_id@vX]` 与来源引用的回答、拒答说明或升级简报。
   - `HumanReviewGateRole`（`deterministic_hitl_gate`）+ [`HITLReviewQueue`](../src/strata_proto/hitl_queue.py)：持久化写入审核工单（`pending_review`），支持人工记录 `approved` / `rejected` / `escalated_external` 及审核备注。

3. **可选外部模型接入边界（[`src/strata_proto/model_interface.py`](../src/strata_proto/model_interface.py)）**
   - 定义抽象基类 `OptionalModelAdapter`，输入被严格限制为经过 `ComplianceVerifierRole` 放行后的 `ModelSynthesisRequest(query, jurisdiction, scheme_id, citations, max_output_tokens)`。
   - 默认实现 `DisabledModelAdapter` 永不发起外部调用；单元测试中仅用内存替身 `MockOptionalModelAdapter` 验证接口契约（确认在 `abstain` 或 `escalate` 分支不会浪费模型调用）。
   - 若未来研究接入本地推理服务（如 Ollama / vLLM）或合规云端 API，只需继承 `OptionalModelAdapter` 并显式传入 `StrataMultiRolePipeline(store, model_adapter=...)`，无需修改上游治理与审计逻辑。
