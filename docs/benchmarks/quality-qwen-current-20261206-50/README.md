# 目前 cRAG＋Qwen：FinanceBench 50 題（主張評測未完成）

暫存時間：2026-12-07 00:21（台北）。Qwen 50題生成已完成；GPT-OSS主張判定已嘗試43題、尚有7題受Groq每日token額度限制。這次重新執行目前 cRAG 的主管 Rewrite、bge-m3、HNSW＋BM25 檢索與 Qwen 生成，並由 Groq GPT-OSS 120B 獨立判定原子主張。

## 三個面向的實測結果

| 面向 | 指標 | 本次結果 |
|---|---|---:|
| 生成結果的準確度 | Token Precision | 9.25% |
| 生成結果的準確度 | Token Recall | 48.90% |
| 生成結果的準確度 | Token F1 | 13.39% |
| 延遲與效能 | 本機 HTTP P90 | 5.337 秒 |
| 延遲與效能 | P95／P99 | 5.927／14.183 秒 |
| 延遲與效能 | Python／HTTP 程序 Peak RSS | 41.54 MiB |
| 抗幻覺能力 | 暫存主張幻覺率（僅12題有效） | **69.35%** |

幻覺率＝（36 個無支持＋7 個矛盾）／62 個可驗證主張；支持 19 個。這是相對實際提供證據的 groundedness 判定，並非所有「無支持」都已證明在現實世界為假。

50／50 題完成且都有檢索來源，失敗0、略過檢索0。主張評測有效 12／50 題、排除 31 題（{'invalid_span': 9, 'invalid_evidence': 22}）；另有 7 題待判定（不是排除）；有效題中 0 題無可驗證主張，記 N/A。排除題的整份主張帳本都不進入幻覺率分子或分母；準確度與延遲仍以全部50題計算。有效覆蓋率 24.00%，排除可能帶來選擇偏差，這個幻覺率不能當成全部50題的完整估計。

原先的6筆是RAGTruth舊回答的定位失敗；本次新生成的50題另有9題回答片段定位失敗、22題證據引文定位失敗，這些是不同樣本。嚴格字串比對可能把空白／格式差異也排除，全部失敗原文已保留供複核，未做人工修復或改標籤。**目前只有12/50題有效，尚無完整且足以代表50題的幻覺率。**

Groq回報下一筆約需等20分鐘（查詢時retry-after 1214秒），不是全部剩餘7題的完成時間。已保留checkpoint，免費額度恢復後可用同一指令續跑；不重做已完成的43筆，也不把未完成題目算作失敗或陰性。

## 六筆定位失敗的排除政策

RAGTruth 既有100筆原始預測保持原樣，依新政策離線重計：有效94筆、排除6筆。排除 ID：1514, 587, 2168, 17199, 616, 57。

- 有效判定準確度：**81.91%＝77／94**。
- Precision 77.19%、Recall 91.67%、F1 83.81%。
- TP／FP／FN／TN＝44／13／4／33。排除的6筆不算誤判、陰性或零幻覺。
- 原先77／100是「全部請求成功判對比例」的歷史診斷，不再當有效樣本準確度。這次是舊預測的重計分，沒有再花 API 用量。
- 後續使用同樣規則處理實際發生的定位失敗，不把這6個公開資料 ID 加入其他任務黑名單。

上面是**判定器校驗**，與本次 cRAG 新回答的**主張幻覺率**是不同指標。

## 固定條件與可比較範圍

與舊 Qwen 基準使用完全相同的50個 FinanceBench ID、seed=20261206、模型digest與生成設定。資料來自 [FinanceBench 公開人工標註](https://github.com/patronus-ai/financebench)，固定原始檔 SHA256 `a5a2aa673e573e55675fc3c0f9aa38c1cf59d2abc91edb077534f71f10a71877`；其公開150題對應證據去重為168頁，415 chunks，並非完整財報集合。正式 FiQA 仍為57,600文件／61,444 chunks，索引 revision122888，前後未變。

- 生成器：qwen2.5:3b；temperature0、context8192、最多420輸出tokens；embedding bge-m3；每題最多3個來源，每段1150字元。每題新對話，測試不包含多輪記憶／附件功能。
- 檢索：正式 HTTP Handler／Chat／階層代理使用目前預設檢索政策；獨立 FinanceBench SQLite，未替換正式 FiQA。
- P/R/F1：規範化後詞元多重集合重疊，逐題計分取macro平均；F1是逐題F1的平均。這不是語意正確率或數值正確率。
- 時間：50次、並行1、每題1次；本機HTTP完整回答，包含Rewrite、embedding、檢索、生成、儲存及JSON回傳，不包含UI渲染、離線建索引或獨立幻覺判定器。P90等採nearest rank ceil(p×N)。
- 記憶體：只量Python／HTTP程序；Ollama RAM／VRAM與C檢索子程序峰值未納入。
- 幻覺評審：openai/gpt-oss-120b、temperature0、seed20261206、reasoning_effort low、嚴格JSONSchema，最多4096完成tokens（包含服務內部推理）。不得見人工答案，只見當題問題與生成器實際取得的來源片段。必須列出全部獨立原子主張，保留原句與證據引文。非人類專家標註；此 claim-ledger prompt 與 RAGTruth 的回答層級 prompt 不同，RAGTruth分數不能直接保證其主張拆分／分類準確度。
- 判定器用量（另計，不算cRAG延遲）：{'prompt_tokens': 80242, 'completion_tokens': 40835, 'total_tokens': 121077, 'retries': 54}。原始耗時、usage與服務指紋逐題保存，未保存隱藏推理。

舊基準只5／50題檢索，Token P/R/F1＝6.13%／32.41%／8.98%、HTTP P90 4.682秒。新基準50／50檢索；F1增加 4.41 個百分點。兩次單次順序測試沒有信賴區間，時差也受模型暖機等因素影響。舊幻覺78.05%由Codex輔助裁決，本次改用GPT-OSS且有排除案例，不能把兩個幻覺率當成同一評審下的嚴格改善幅度。

## 重跑方式

生成新回答請使用新的輸出目錄，以保留當前凍結結果：

```bash
python3 bench/run_quality.py --samples 50 --model qwen2.5:3b --out docs/benchmarks/quality-qwen-NEW-RUN
```

已設定GROQ_API_KEY的WSL環境可執行：

```bash
python3 bench/run_claim_review.py --out docs/benchmarks/quality-qwen-NEW-RUN
```

Windows User key的安全續跑方式請見隨附PowerShell啟動檔。它透過stdin傳入子程序記憶體，不把key放進參數、檔案或日誌。本次checkpoint續跑會略過43筆既有API預測，只處理未完成題目，完成後再匯出統計。
