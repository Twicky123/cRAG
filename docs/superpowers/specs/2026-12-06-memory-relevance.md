# Memory relevance threshold

User requested previous-memory similarity against the latest message; cosine >= 0.70 receives primary priority.

Each saved Query+Response is one unit; the older summary is a separate unit. bge-m3 embeds all units locally. Historical embeddings are cached by conversation/unit/model/content hash in the same SQLite database. Cached float32 vectors are normalized before scoring; cosine is rounded to six decimals for a stable inclusive 0.70 boundary.

Select at most three primary units and two continuity units. Primary quota is 80% (1,920 characters) and secondary quota is at most 20% (480 characters); unused primary quota is never reassigned to secondary memory. No qualifying unit means no primary group; two recent/summary units can retain continuity. These are context-selection and quota weights, not transformer attention weights or probabilities of truth. Latest user corrections retain priority.

Return per-unit scores, selected tier, quota weight, cache hits/misses and ranking latency in turn details. Keep reference data in user context, never elevate memory to system instructions. Embedding failure explicitly falls back to the previous recent-turn/summary path. Enforce browser and conversation ownership before reading/embedding; all existing turns remain stored.

Verification: threshold boundary, cache persistence/invalidation, isolation, no false promotion, invalid vectors, prompt wiring, fallback; then actual bge-m3 and end-to-end chat tests. Update diagram B09 from proposed W_i to measured similarity plus primary/secondary branches.
