# Ethics, Governance Boundaries, and System Limitations

## 1. Ethical and Compliance Boundaries in Australian Strata Management

1. **No Legal or Financial Advice**
   - Australian strata management is governed by state-specific legislation (for example, Queensland's *Body Corporate and Community Management Act 1997 (QLD)* and its regulation modules, and New South Wales's *Strata Schemes Management Act 2015 (NSW)*), and each scheme also registers its own Community Management Statement (CMS) and by-laws.
   - This prototype operates exclusively on **synthetic research documents** and marks every output as not legal advice. Inquiries involving tribunal proceedings (QCAT, NCAT, VCAT), litigation, or formal legal interpretation are blocked from automated answering by the policy gate and escalated to a principal strata manager or licensed legal counsel.

2. **Human Accountability and Final Decision Authority**
   - For high-impact actions — including expenditure approvals, penalty interest waivers, formal contravention notices, insurance excess allocation disputes, and conflicting governance bulletins — the prototype has no authority to act autonomously. It enqueues tickets in `HITLReviewQueue` for authorized strata managers or committee members to review and sign off, recording reviewer identity, timestamp, and rationale for auditability.

3. **Privacy and Data Minimization (Offline-by-Default)**
   - The repository contains zero real resident names, lot addresses, financial ledgers, correspondence, or proprietary agency records.
   - By default, execution is 100% offline with zero network calls and no external API keys. Any future deployment involving real resident records and external models would require compliance with the Australian *Privacy Act 1988 (Cth)* and the Australian Privacy Principles (APPs), including PII redaction, data residency controls, and strict access management.

---

## 2. Honest Technical Limitations

1. **No Real LLM or Semantic Understanding**: The built-in pipeline uses deterministic rules and BM25 lexical matching. It fails on colloquial paraphrases (`EDGE-01`, `EDGE-02`), brand-name entity references (`EDGE-04`), and negation/conditional premises.
2. **No Multi-Document Arithmetic or Logical Synthesis**: As demonstrated by `EDGE-03`, the template drafter concatenates verified source excerpts rather than executing cross-document arithmetic comparisons or conditional deduction (such as verifying `2,100 <= 2,500` to synthesize a direct operational determination).
3. **Conflict Detection Relies on Explicit Metadata**: Active conflict detection depends on the explicit `conflict_group` tag in document metadata. The prototype does not automatically detect latent semantic contradictions across unstructured meeting minutes, historical by-laws, or ad hoc committee emails (automated contradiction / NLI detection remains open research).
4. **Small Synthetic Scale and Non-Held-Out Development Benchmark**: Thirty synthetic queries and 17 versioned documents are sufficient to test mechanism correctness and ablation behavior, but do not capture the scale or noise of real Australian strata archives (tens of thousands of scanned PDFs, multi-year minutes, maintenance photos, and financial tables). Furthermore, [`data/eval_benchmark.json`](../data/eval_benchmark.json) was inspected during debugging with two rubric corrections (`ABS-01` and `EDGE-03`) and threshold tuning after observing first-pass errors. It is **NOT an independent held-out test set** and carries development-set optimism bias; rigorous follow-up evaluation requires a strictly isolated, blind-annotated held-out test set built with domain practitioners.
5. **Resource Metrics Are Proxy Indicators**: `mean_context_chars`, `mean_estimated_token_proxy`, and local millisecond latency are relative proxy indicators only. They do not measure actual LLM token consumption, GPU energy (Wh / CO₂e), or real inference throughput.

---

## 3. Future Research Directions

This prototype provides a reproducible deterministic baseline and governance wrapper that future research can extend along three concrete axes:

- **Hybrid Retrieval and Domain Semantics**: Retain version resolution, effective-date filtering, and jurisdiction/scheme isolation as hard upstream constraints while introducing dense/hybrid retrieval, temporal knowledge graphs, and NLI-based contradiction detection to address vocabulary mismatch (`EDGE-01`, `EDGE-02`, `EDGE-04`) and unlabelled conflicts.
- **Constrained LLM Synthesis and Verifiable Faithfulness**: Use the `OptionalModelAdapter` boundary to evaluate open-weight domain-adapted models (e.g., 7B–8B parameter models) against larger hosted models under identical verified citation contexts, measuring faithfulness, hallucination rate, and measured compute/energy-versus-accuracy trade-offs.
- **Empirical Human-in-the-Loop Evaluation**: Conduct controlled user studies with licensed strata managers to test whether citation-grounded HITL briefs actually reduce handling time and compliance errors while mitigating reviewer automation bias.
