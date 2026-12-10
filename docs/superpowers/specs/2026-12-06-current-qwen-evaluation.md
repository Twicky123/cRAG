# Current cRAG + Qwen evaluation

User-authorized scope: exclude span-location failures from subsequent scored denominators, disclose exclusions, then regenerate the same FinanceBench 50 questions with the current cRAG Qwen pipeline. Preserve historical raw runs.

The response-level RAGTruth calibration uses only valid predictions: 94 scored, 6 excluded. Its historical all-request success fraction is retained as a diagnostic, not primary accuracy. Never treat an excluded prediction as negative or a zero-hallucination answer. Do not blacklist these source IDs from other experiments.

The new generator run uses production HTTP handling, current default-retrieval policy, Qwen 2.5 3B, bge-m3 and HNSW+BM25 on the isolated 168 published evidence pages / 415 chunks. Use the same 50 IDs/seed/settings as before. Do not alter the production FiQA database.

GPT-OSS 120B independently lists and classifies all distinct verifiable atomic claims using only the actual question and retrieved snippets. No gold answer enters its input. Literal response spans and quoted source evidence are validated. Whole invalid ledgers are excluded and retained for audit; no-claim refusals are separately N/A. Main hallucination rate pools unsupported + contradicted claims over all claims in valid ledgers. Generator P/R/F1 and latency still include all 50 requests. This is an automated estimate, not human truth or a directly controlled comparison to the old Codex-assisted claim judge.

Implementation order: failing tests; reusable existing secure Groq transport; claim evaluator with resumable frozen inputs; offline scoring and exclusion policy; reports/page; tests and independent recomputation. Preserve credentials only in process memory. Quota exhaustion checkpoints and stops honestly, without changing provider or buying capacity.
