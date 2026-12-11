# NeuroAudit Empirical Evaluation Report

> **Benchmark Version:** `1.0.0` | **Total Cases:** `20` (`10` corrupted across `8` semantic bug categories + `10` aligned controls) | **Source Artifact:** `benchmark/results/s20_four_config_results.json`

## 1. Experimental Setup & Ablation Configurations

We evaluated NeuroAudit on 20 reproducible microservice event-stream cases mapped to real branches of `demo/chargesphere` (`main` plus 8 isolated `bug/*` semantic defect branches covering `charging-service`, `billing-service`, and `settlement-service`):

| Config ID | Pipeline Name | Capabilities Enabled |
| --- | --- | --- |
| **A** | `json_schema_only` | Draft 2020-12 JSON Schema structural validation (`benchmark/event_schemas.json`) only. No cross-service code/rule visibility. |
| **B** | `deterministic_rules` | Repository AST/model extraction (`S05`) + deterministic cross-service semantic detectors (`S06`, `S13a..S13g`) yielding `CANDIDATE` findings. No RAG, no LLM, no sandbox execution. |
| **C** | `hybrid_rag_llm` | Role-separated Hybrid RAG (Qdrant + BM25 + RRF over `chunk_inventory`, `project_model=None`) + chunk classifier (`OfflineRagChunkClassifier`; live Gemini supported via `--llm-mode gemini`). No AST rules, no Neo4j graph, no sandbox. |
| **D** | `graph_rag_rules_verify` | Full NeuroAudit 8-stage LangGraph pipeline (`S14..S17`): deterministic detectors + Five-Pipeline Router + Neo4j Knowledge Graph expansion + Cross-Encoder Reranker + Line-Preserving Compressor + citation-validated Diagnosis + live Docker sandbox verification (`neuroaudit-sandbox:latest`). |

> **Evaluation Modes Used:** Results below were executed in deterministic offline mode (`--llm-mode offline` with `LocalSemanticEmbedder` and `LocalCrossEncoderReranker`, plus `EvidenceGroundingLLM` enforcing strict span citation validation via `validate_diagnosis_citations`) paired with **live disposable Docker sandbox execution (`--sandbox-mode docker`, `--network=none`, `--read-only`)** for Configuration D.

## 2. Detection & Verification Effectiveness

| Config | TP | FP | FN | TN | Precision | Recall | F1 Score | FPR | Evidence Accuracy | Test Reproduction Rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `json_schema_only` | 0 | 0 | 10 | 10 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| `deterministic_rules` | 10 | 0 | 0 | 10 | 1.00 | 1.00 | 1.00 | 0.00 | 1.00 | 0.00 |
| `hybrid_rag_llm` | 4 | 0 | 6 | 10 | 1.00 | 0.40 | 0.57 | 0.00 | 0.10 | 0.00 |
| `graph_rag_rules_verify` | 10 | 0 | 0 | 10 | 1.00 | 1.00 | 1.00 | 0.00 | 1.00 | 1.00 |

### Key Detection Findings
- **Why JSON Schema fails silently (Config A):** Every single corrupted event payload (`corrupt-01`..`corrupt-10`) passed Draft 2020-12 schema validation with `0` schema errors (`Recall = 0.00`), proving structural contract checks alone are blind to unit, currency, timezone, state, ordering, idempotency, foreign-key semantics, and invariant bugs.
- **Deterministic rules close recall without over-flagging (Config B):** `S06` + `S13a..S13g` rules achieved `1.00` Precision, `1.00` Recall, `0.00` FPR, and `1.00` Evidence Accuracy, but cannot prove exploitability (`Test Reproduction Rate = 0.00`) or produce graph-assisted explanations.
- **Why pure Hybrid RAG alone under-retrieves cross-service bounds (Config C):** Without AST detectors or Neo4j graph hops, Config C achieved `1.00` Precision (0 false positives) and `0.40` Recall (`4/10`), detecting producer-visible defects (`corrupt-04`, `05`, `06`, `08`) while missing consumer-side constant mismatches, dropped deduplication guards, and cumulative refund invariants crowded out of top-k by DTO/test chunks.
- **Graph-RAG + Deterministic Rules + Sandbox Verification achieves complete verification (Config D):** Combines `1.00` Recall, `1.00` Evidence Accuracy, `0.00` FPR, and **`1.00` live Docker sandbox reproduction (`VERIFIED`)** across all `10` corrupted cases.

## 3. Detection Latency Breakdown (ms)

| Config | Min (ms) | Median p50 (ms) | Mean (ms) | p95 (ms) | Max (ms) | Valid Controls Mean (ms) | Corrupted Bugs Mean (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `json_schema_only` | 0.12 | 0.26 | 0.32 | 0.63 | 0.82 | 0.39 | 0.25 |
| `deterministic_rules` | 641.73 | 642.86 | 684.45 | 863.69 | 863.69 | 641.73 | 727.17 |
| `hybrid_rag_llm` | 218.52 | 434.03 | 419.30 | 444.56 | 447.12 | 439.40 | 399.21 |
| `graph_rag_rules_verify` | 883.77 | 3375.58 | 3964.38 | 7949.89 | 7949.89 | 943.64 | 6985.12 |

> Note: In Configuration D, clean repositories (`valid-01`..`valid-10`) complete detection + graph-RAG retrieval with no Docker container spawned; corrupted branches execute disposable `neuroaudit-sandbox:latest` pytest verification containers (`--network=none --read-only --cpus 1.0 --memory 512m`), accounting for the majority of the corrupted latency.

## 4. Per-Category Semantic Bug Coverage

| Semantic Bug Category | Severity | Cases | A (`JSON Schema`) | B (`Det. Rules`) | C (`Hybrid RAG`) | D (`Full + Graph`) | D Sandbox `VERIFIED` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `UNIT_MISMATCH` | CRITICAL | 1 | 0/1 | 1/1 | 0/1 | 1/1 | 1/1 |
| `CURRENCY_MISMATCH` | CRITICAL | 2 | 0/2 | 2/2 | 0/2 | 2/2 | 2/2 |
| `TIMEZONE_MISMATCH` | HIGH | 1 | 0/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| `STATE_TRANSITION_MISMATCH` | CRITICAL | 1 | 0/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| `EVENT_ORDERING_VIOLATION` | HIGH | 1 | 0/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| `IDEMPOTENCY_MISSING` | HIGH | 1 | 0/1 | 1/1 | 0/1 | 1/1 | 1/1 |
| `RELATIONSHIP_MISMATCH` | HIGH | 1 | 0/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| `INVARIANT_VIOLATION` | CRITICAL | 2 | 0/2 | 2/2 | 0/2 | 2/2 | 2/2 |

## 5. RAGAS Retrieval & Faithfulness Evaluation

Computed over `ragas.SingleTurnSample` / `EvaluationDataset` representations comparing `retrieved_context_ids` against ground-truth `relevant_rag_files`, AP@K over ranked `retrieved_contexts` (`Context Precision`), claim-level citation verification (`Faithfulness`), and verdict alignment (`Answer Relevancy`):

| Config | Context Precision (All) | Context Precision (Corrupted) | Context Recall (All) | Context Recall (Corrupted) | Faithfulness (Corrupted Coverage) | Faithfulness (On Emitted Diagnoses) | Answer Relevancy | Citation Grounding Rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `json_schema_only` | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.5000 | 0.0000 |
| `deterministic_rules` | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 1.0000 | 0.0000 |
| `hybrid_rag_llm` | 0.9609 | 0.9757 | 0.5000 | 0.5667 | 0.3250 | 0.8125 | 0.6625 | 0.4000 |
| `graph_rag_rules_verify` | 0.9888 | 0.9823 | 0.5667 | 0.7000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |

### Retrieval & Grounding Observations
- **Graph expansion improves corrupted-case Context Recall (`0.5667` -> `0.7000`):** Traversing `Service-PRODUCES->Event<-CONSUMES-Service` edges and issuing per-matched-service pulls ensures downstream consumer handlers and `domain-rules.md` survive top-k pruning alongside upstream producers.
- **Context Recall remains < `1.00` due to test/config chunk competition:** Files like `schema.sql` (`corrupt-07`, `09`, `10`), `PaymentStatus.java` (`corrupt-05`), and `BillingService.java` (`corrupt-01`) occasionally rank outside compressed top-10 context windows when `*Test.java` and POJO getter chunks match overlapping tokens — highlighting clear headroom for production-source priority weights and larger rerank budgets.
- **Strict Faithfulness Enforcement:** Configuration D enforces `validate_diagnosis_citations()` over every diagnosis section (`what`, `origin`, `impact`, `why`, `fix`), maintaining `1.0000` grounded citation fidelity across all 10 corrupted cases.

## 6. Honest Limitations & Threats to Validity

1. **Benchmark Scope & Synthetic Defect Injection:** All 20 benchmark cases evaluate single-repository snapshots of one Spring Boot reference application (`demo/chargesphere`: 3 services, 3 Kafka topics). Real-world multi-repo enterprise polyglot estates will contain richer indirection, reflection, MapStruct/Spring Cloud Stream bindings, and custom serializers that our current regex/tree-sitter extractors do not yet model.
2. **Offline Deterministic Embedder, Reranker & Diagnosis Adapter vs Live Gemini/BGE-M3:** Default reproducible CI runs use `LocalSemanticEmbedder` (hashed subword + bigram 1024-d vectors), `LocalCrossEncoderReranker`, and `EvidenceGroundingLLM` / `OfflineRagChunkClassifier` without making external network API calls. While NeuroAudit integrates the real `BAAI/bge-m3`, `BAAI/bge-reranker-base`, `GeminiLLMClient`, and `ragas` `SingleTurnSample` APIs, dense neural retrieval and live Gemini LLM variance/hallucination rates require `--llm-mode gemini` + neural backends when `GEMINI_API_KEY` and GPU/model weights are provisioned.
3. **Deterministic RAGAS Metrics vs LLM-as-Judge RAGAS:** Because our default benchmark executes reproducibly offline without paid LLM-judge calls, RAGAS `Context Precision`, `Context Recall`, `Faithfulness`, and `Answer Relevancy` are computed deterministically over exported `ragas.SingleTurnSample` records (`retrieved_context_ids`, `reference_context_ids`, `retrieved_contexts`, and validated claim citations) rather than OpenAI/Gemini LLM-as-Judge decomposition.
4. **Shared Branch Caching During Sequential Runs:** Repeated evaluations sharing `main` (10 valid controls) or multi-case bug branches (`bug/currency-mismatch`, `bug/business-invariant`) cache repository ingestion/model extraction and branch-level workflow verification per run; cold uncached per-project latency on larger repositories would scale with repository file count and Maven/Docker startup overhead.
5. **Sandbox Test Generation Generalization:** While extended contract tests (`S20`) verify all 8 semantic categories inside `--network=none --read-only` Docker containers for ChargeSphere's Java conventions (`PaymentEventProducer`, `SettlementService`, `BillingService`, `ChargingEventProducer`), arbitrary unseen microservice codebases would require generic AST-parametrized test synthesis or JUnit Maven execution inside a heavier JDK sandbox image.
