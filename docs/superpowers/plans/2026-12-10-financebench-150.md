# FinanceBench150 execution plan

1. Generate150 fresh answers through existing runner in visible PowerShell. Preserve raw answers/timing and model/source hashes.
2. Test official category aggregation, no-gold H input, identical A prefix, literal ID resolution and invalid-ID rejection.
3. Add isolated compact two-phase judge and checkpoint runner, reusing secured Groq transport.
4. Run all paired H/A reviews, freezing H results before sending references; retain actual usage/cache/fingerprints.
5. Export category accuracy plus existing metrics, exclusions/N/A, raw rows; independently recompute and verify FiQA unchanged.
6. Update evaluation page and deliver report/CSV/figure/audit bundle. No GitHub push requested.
