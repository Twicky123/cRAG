# cRAG 資料來源邊界修正

## 決策
既有知識庫是 FiQA 純文字語料，PDF、圖片與 MD 是使用者在提問時附加的資料。附件解析與 Rewrite 不屬於知識庫 Ingestion，不建立附件向量索引。此文件取代先前將上傳檔案加入三個向量資料庫的設計。

## 現行流程
Step 1：FiQA → Parse → Chunk → bge-m3 → 持久化 HNSW；Chunk 同時建立 FTS5。所有索引及版本資訊仍位於同一 FiQA SQLite。

Step 2：使用者問題＋明確選取的附件 → Attachment Supervisor → MD 本機解析／PDF 或圖片 LlamaParse → 本機 Rewrite → Query/Retrieval Supervisor → 最多三個 FiQA 子查詢 → RRF 去重 → Context Assembly。只讀附件即可完成的問題可跳過知識庫檢索；明確要求查詢 FiQA 時不可被小模型略過。

附件原文是 [A1] 等，FiQA 原文證據是 [S1] 等；改寫不是獨立證據。未選取附件不會自動送入模型。回答歷史中的附件資訊仍可經對話記憶供後續參考。

Step 3：Ollama 回答 → 儲存問答、附件 ID、證據與耗時 → 回傳附引用答案。Memory 相似度門檻 0.70、主要配額 80%／次要配額上限 20% 保持不變。

## 儲存及相容性
保留 data/documents 中的原檔、解析原文與改寫，作為私有附件紀錄；它不是知識庫資料來源。舊 indices 表及附件索引檔保留作復原，現行程式不會讀取、建置或更新它們。FiQA 資料不遷移、不重建。

API 沿用 /api/documents 上傳與查詢處理狀態，訊息 POST 明確傳入 attachment_ids（最多三份）。scope=documents 已停用；all/fiqa 皆只查同一知識庫。後端驗證附件格式、使用者權限、處理狀態與提示長度。超過附件共 6,000 字元預算時標記截斷與省略片段數。

## 驗證範圍
36 個後端測試包含附件不建索引、明確選取、權限隔離、截斷提示、單一 FiQA 查詢、部分代理失敗、記憶快取與註解。
真實模型整合結果另存 cRAG-attachment-validation.json。新 PDF／圖片雲端解析需要執行服務的程序內有 LlamaParse API key；本次可重用先前真實雲端解析測試產生的合成附件內容驗證生成鏈路，不消耗新雲端額度。
