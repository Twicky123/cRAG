# Default Retrieval and RAGTruth Implementation Plan

**Goal:** Remove erroneous retrieval vetoes and measure a reproducible hallucination detector against public human labels.
**Architecture:** A conservative deterministic skip policy controls retrieval; LLM supervisors only rewrite. A separate stdlib evaluator joins RAGTruth source/context and existing responses, blinds the local detector to labels, then scores frozen predictions.
**Stack:** Existing Python/Ollama/SQLite/C HNSW; no new installed dependencies.

## 1. Routing
- [x] Add web/test_retrieval_policy.py regressions for the actual AMCOR false/query contradiction, empty rewrite, clear greetings/translations, mixed requests, attachment false veto, and legacy None.
- [x] Run python3 -m unittest test_retrieval_policy -v in web; observe failures.
- [x] Add retrieval_policy.skip_retrieval(question), change Chat.search_plan to rewrite with original-question fallback, and make HierarchicalAgents.plan use the same skip policy and reject empty tasks.
- [x] Adjust superseded memory/attachment-only skip tests and system-prompt retrieval guidance; run all web tests.
- [x] Replay the frozen 50 FinanceBench questions through actual planner calls in a visible terminal. Save routing decisions without regenerating answers or rewriting old scores.

## 2. RAGTruth
- [x] Pin official dataset commit and file hashes. Inspect official label policy and test split.
- [x] Test deterministic stratified sampling, source disjointness, label blinding, complete-context bounds, literal span validation, invalid-output accounting, and confusion-matrix metrics before implementation.
- [x] Add bench/hallucination_judge.py and bench/run_ragtruth.py. Fixed prompt/model/temperature, only question/context/answer in model input. Freeze predictions and score separately.
- [x] Run 100 cases in a visible terminal with JSONL checkpoints. Report all failures and class counts; no test-set prompt tuning.

## 3. Delivery
- [x] Save report, manifest, predictions/metrics CSV and JSON under docs/benchmarks and outputs; expose validation as a diagnostic inside the existing anti-hallucination axis.
- [x] Confirm relevant tests, diff formatting, existing FiQA counts, and live evaluation page. Keep original generator quality results visibly labeled as the pre-fix baseline.
