# Generation quality and hallucination evaluation

User definitions: answer-token Precision=TP/(TP+FP), Recall=TP/(TP+FN), F1=2PR/(P+R), and claim hallucination=(unsupported+contradicted)/all verifiable generated claims. Metrics remain under accuracy, latency/performance, and hallucination resistance; no combined score.

Use FinanceBench's 150 public human-annotated QA/evidence records. A deterministic stratified sample of 50 questions is fixed before generation. Build a separate text-only evaluation index from the deduplicated published evidence pages across all 150 cases. Never index questions, gold answers or justifications. This controlled evidence-page corpus is not the full financial-report collection and does not measure FiQA answer accuracy.

Use the current production Chat, memory ranker, supervisor, C HNSW+BM25 retrieval, system prompt, model and top-three chunk/context limits through an isolated local HTTP server. One conversation per case prevents cross-question memory leakage. Gold answers enter scoring only. Preserve the deployed FiQA database and user chat records.

English token rules: Unicode NFKC, lowercase, remove only S/A citation markers, lexical words/numbers/currency/percent tokens; preserve number signs and decimal values, normalize thousands separators and trailing decimal zeroes. Count token multisets, score whole generated answers, choose a single best-F1 reference, then macro-average per-question P/R/F1. Empty/failed answers receive zero answer scores.

Save per-case HTTP elapsed time and production planning/retrieval/generation timings. Percentiles use nearest rank ceil(p*N), with N, failures, model and corpus hashes recorded. Report evaluator-process peak RSS separately from the unmeasured Ollama process.

Hallucination annotations decompose actual output into atomic assertions, retaining literal answer spans. A fixed independent Codex evaluator checks the model-visible question and retrieved sources only. Question-defined formulas may cite Q; no unseen gold answers are evidence. supported/contradicted labels require a verbatim whitespace-normalized source quote; unsupported means no visible support. No-claim refusals are N/A for claim rate, never automatic zero. No unresolved labels silently become supported. This is model-assisted adjudication, not a human-expert ground truth rate. Store its complete provenance and limitations.

Private source/evidence/full answer ledgers stay under ignored data/evaluation. Public output contains question IDs, scores, counts and timings, plus metadata and a report. Add results to the existing evaluation page only after measurements and ledger validation pass.

Official data: https://github.com/patronus-ai/financebench
