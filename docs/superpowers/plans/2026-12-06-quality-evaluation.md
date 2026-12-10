# Implementation plan

1. Test token multiset scoring, decimal/citation handling, macro averages, nearest-rank percentiles and claim-ledger validation.
2. Add bench/quality_metrics.py and bench/run_quality.py; isolate FinanceBench preparation, HTTP execution, checkpoint/resume and score export.
3. Run the fixed 50-question sample with the production modules and local Ollama; preserve every raw result and context privately.
4. Independently adjudicate every generated factual claim against its visible context, validate quotes and spans, finalize rates and per-case CSV.
5. Publish the three-axis summary in docs and the existing evaluation page, save chart-ready data and a standalone figure, run checks and verify the page in the browser.
