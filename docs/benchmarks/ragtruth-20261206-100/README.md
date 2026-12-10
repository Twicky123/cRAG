# cRAG：預設檢索修正與 RAGTruth 判定器驗證

## 路由修正

只有明確的獨立問候與純翻譯會跳過檢索。其他問題，包括記憶提問與附件摘要，預設搜尋；混合翻譯與查詢也搜尋。主管代理只負責 Rewrite，無權以 false 或空查詢關閉搜尋。Rewrite 無效時改用原問題。附件仍只作本次問題上下文，不加入知識庫。

同一批 FinanceBench 50題重播了實際 Rewrite、bge-m3 與 HNSW＋BM25：檢索由 5/50 變成 **50/50**，50/50 有來源，搜尋失敗 0。重播未重新生成回答，所以原先 6.13%／32.41%／8.98% 與 78.05% 是修正前基準，不能當作修正後成績。正式 FiQA 仍是57,600文件、61,444 chunks；重播使用獨立 FinanceBench 證據頁索引。

## RAGTruth 人工標籤盲測

判定器是固定 `qwen2.5:3b` 本機基準，與先前 Codex 輔助逐項核對不同；本次結果不能追認舊的78.05%已經人工驗證。模型 digest、prompt、程式、資料版本及設定見 metadata.json。

資料：[RAGTruth 官方專案](https://github.com/ParticleMedia/RAGTruth)，commit `c103204b9ce28d6bbad859304bf30de72b8ed8fe`。官方 test 2,700筆，排除 quality 非 good 及完整輸入超過12,000 UTF-8 bytes 者；不截斷來源。符合條件 2666 筆，排除 {"complete_input_too_large": 9, "quality": 25}。固定 seed 20261206，抽樣100筆，人工有幻覺50、無幻覺50，QA／Summary／Data2txt 分別 {'Summary': 34, 'QA': 34, 'Data2txt': 32}；每個 source_id 只取一筆，共100個來源。

人工標籤、標註者註解、生成模型名稱未送給判定器。判定器只看原問題、完整來源與既有回答；預測先寫入 JSONL，之後才與人工標籤計分。沒有用 test 標籤調整 prompt 或訓練模型。

| 指標 | 結果 | 分母與定義 |
|---|---:|---|
| 全部100筆準確度 | **18.00%** | (TP＋TN)/100，失敗算未判對 |
| 有效輸出率 | **41/100（41.00%）** | 有效判定／全部請求 |
| 偵測 Precision | 43.90% | TP/(TP＋FP)，限有效判定 |
| 偵測 Recall | 100.00% | TP/(TP＋FN)，限有效判定 |
| 偵測 F1 | 61.02% | 有效判定的 Precision／Recall 調和平均 |
| TP／FP／FN／TN | 18／23／0／0 | 陽性代表回答含幻覺 |
| 判定失敗 | **59** | 不當作陰性，不藏進 TN |

本輪有效輸出全部判成「有幻覺」（TP＋FP=41，TN＋FN=0），沒有有效的陰性預測。加上59筆輸出驗證失敗，目前這個固定prompt＋3B判定器不適合直接作為最終自動標註工具；不能只看有效判定Recall而認為可靠。

RAGTruth 官方回答層級規則：只要人工 labels 有至少一個片段就算陽性，包括 implicit_true（內容可能真實，但不受當輪來源支持）。預測有至少一個逐字對上原回答的幻覺片段就算陽性。無法解析、輸出截斷或片段不是原回答子字串，皆記失敗。有效判定的P/R/F1必須與有效輸出率一起解讀。

這些是**幻覺判定器的回答層級偵測成績**，不是 cRAG 生成答案的詞元 P/R/F1，也不是「錯誤主張數／全部主張數」的主張幻覺率。平衡抽樣50/50是驗證設計，不能用來估計正式服務的幻覺盛行率。本機判定器與目前 cRAG 生成器使用同一模型，未提供獨立模型複核；這次沒有設定或宣稱通過合格門檻。新生成回答仍需要自己的標註。

## 重跑

```powershell
wsl -d Ubuntu --cd /home/bigi93/projects/cRAG -- make test-quality
wsl -d Ubuntu --cd /home/bigi93/projects/cRAG -- python3 bench/run_ragtruth.py --samples 100 --out docs/benchmarks/ragtruth-new-run
```

只重算本輪已凍結預測（不重新呼叫模型）：

```powershell
wsl -d Ubuntu --cd /home/bigi93/projects/cRAG -- python3 bench/run_ragtruth.py --samples 100 --out docs/benchmarks/ragtruth-20261206-100 --score-only
```

逐筆預測在本機 `data/evaluation/runs/ragtruth-20261206-100/predictions.jsonl`。公開成績與誤判案例見 cases.csv、errors.json、review-errors.json。原資料與來源請使用官方固定版本；保留 RAGTruth 原作者授權與出處。
