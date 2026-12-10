# Groq judge implementation plan

1. Preserve the old evaluated source and metadata; add regressions for strict Groq payload, literal span validation, reasoning-output exclusion, missing-key failure, bounded retries, and offline legacy scoring.
2. Observe failing tests; add a focused Groq transport, retain the shared prompt/schema/validation, and make the evaluator provider-aware with Groq as the new-run default. Keep old scoring network-free.
3. Run tests, then use a synthetic non-benchmark request to verify authentication/protocol. Run the same 100 official test cases in a visible terminal with checkpoints and rate-limit handling. Do not tune from test labels.
4. Verify hashes, recalculate frozen scores, publish side-by-side metrics, timing/token CSV and all error cases, update the existing anti-hallucination evaluation section, and verify it in the browser. Keep all historical measurements labeled and unchanged.

## Completed

Groq default judge and secure PowerShell launcher implemented. Same 100 fixed inputs verified; accuracy_all_cases=0.77, valid=94, failed=6, valid F1=0.8380952381. Offline scoring is identical; baseline and FiQA retained. 27 quality tests and 42 web tests passed. Reports, token usage, error cases and comparison chart published; live evaluation page and download routes verified.
