# Current Qwen validation plan

1. Test explicit invalid-prediction exclusion, quote validation, and gold-answer isolation.
2. Regenerate the same 50 questions through current cRAG + Qwen and preserve raw responses.
3. Run frozen-input GPT-OSS claim review with secure key bridge and checkpoints.
4. Score valid ledgers only; report all exclusions and no-claim N/A separately.
5. Independently recompute scores, verify FiQA unchanged, publish report/CSV/figure and update evaluation page.
