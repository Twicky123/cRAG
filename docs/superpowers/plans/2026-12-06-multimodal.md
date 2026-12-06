# Multimodal hierarchical retrieval implementation plan

Approved: user selected LlamaParse cloud free allowance, 2026-12-06.

Goal: upload MD/PDF/images, preserve original evidence, rewrite locally, partition persistent HNSW+BM25 indices, delegate bounded retrieval tasks, and render citations in the existing UI.

1. Parser slice: standard-library LlamaParse v2 multipart upload + bounded polling, Markdown local parser; fake transport tests validate response nesting, quota errors, no key and page provenance.
2. Document slice: owner-scoped catalog, validated uploads, background state machine, safe original download; original/rewrite mapping; isolated C import builds full new per-owner/modal generation and atomically switches catalog pointer only after count and HNSW verification. Existing FiQA unchanged.
3. Agent slice: validated supervisor JSON chooses at most three modal tasks, one per modality. Separate worker prompts inspect ranked candidates; coordinator preserves retrieved original evidence and IDs. All-Ollama budget serialized to avoid GPU contention; no unbounded recursion.
4. Integrate server and existing UI: upload control, status polling, source scope, original links, agent timing trace; preserve memory and diagram review endpoints. Generalize final prompt to multiple corpora.
5. Verify: new unit tests first, full web tests, fake-provider HTTP integration, real MD+Ollama+C HNSW upload/search/restart smoke test; browser upload and citations. Cloud integration test requires user-configured key; never claim it ran without one.
6. Update architecture and docs to actual implementation, flag separately the previously proposed memory chunking/W_i. Start production terminal visibly; keep local preview open.

Constraints: Python stdlib only, uploads <=10 MiB, max100 PDF pages per job, bounded parsed text/chunk count/timeout; owner determined from server cookie, no client filesystem paths or external URLs; no automatic paid fallback or key storage in browser. Free quota is an account configuration, not something the app can promise from an API key. Preserve previous available index on failure. Do not create git commits with unrelated existing dirty changes.
