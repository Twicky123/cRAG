# cRAG 架構圖標籤與批次修改表

編號對應圖片與 draw.io 方框。修改 JSON 的 text 後重新產圖；annotation 保存意見，不會印入圖片。

| 編號 | 區塊 | 目前文字（↵ 表示換行） | 標註／修改意見 |
|---|---|---|---|
| A01 | Step 1 | 既有知識庫來源 ↵ FiQA 純文字語料 |  |
| A02 | Step 1 | Parse ↵ 讀取語料與文件 ID |  |
| A03 | Step 1 | Chunk ↵ 文字切塊・保留來源 ID |  |
| A04 | Step 1 | Embedding Model ↵ bge-m3・1024 維 |  |
| A05 | Step 1 | FTS5 文字索引 ↵ 供 BM25 查詢 |  |
| A16 | Step 1 | HNSW Graph ↵ 持久化節點與連線 |  |
| A06 | Step 1 | FiQA SQLite ↵ Chunks＋Vectors ↵ HNSW＋FTS5 |  |
| A15 | Step 1 | 資料異動 → 標記失效 → 重建圖 ↵ 保存索引版本與原文來源 |  |
| B01 | Step 2 | Prompt / Query ↵ 使用者最新問題 |  |
| B03 | Step 2 | 使用者提問附件（選填） ↵ PDF・PNG / JPG・MD ↵ 不加入知識庫索引 |  |
| B04 | Step 2 | Attachment Supervisor ↵ 型別檢查・分派解析 |  |
| A08 | Step 2 | Markdown Parser ↵ 本機解析・保留結構 |  |
| A09 | Step 2 | PDF Parser Agent ↵ LlamaParse・頁面／表格 |  |
| A10 | Step 2 | Image Parser Agent ↵ LlamaParse・圖像文字化 |  |
| A11 | Step 2 | Attachment Rewrite Agent ↵ Ollama 理解／整理附件 ↵ 保留原文・頁碼・附件 ID |  |
| B02 | Step 2 | Query / Retrieval Supervisor ↵ 問題＋附件＋相關記憶 ↵ Rewrite・最多 3 個子問題 |  |
| B11 | Step 2 | Knowledge Retrieval Agent ↵ bge-m3 查詢向量 ↵ 同一 FiQA：HNSW＋BM25 |  |
| B06 | Step 2 | Evidence Coordinator ↵ RRF・去重・保留證據來源 |  |
| B07 | Step 2 | Context Assembly ↵ 問題＋FiQA 證據 [S] ↵ 本次附件原文 [A]＋記憶／規則 |  |
| B08 | Step 2 | Conversation Memory ↵ 歷史 Query＋Response／摘要 ↵ SQLite 持久化向量快取 |  |
| B09 | Step 2 | Memory Relevance ↵ cosine(Memory, latest input) ↵ threshold = 0.70 |  |
| B14 | Step 2 | Primary Memory ↵ similarity >= 0.70 ↵ 80% 記憶配額 |  |
| B15 | Step 2 | Recent Context ↵ similarity < 0.70 ↵ 20% 記憶配額 |  |
| B10 | Step 2 | Existing System Prompt |  |
| C01 | Step 3 | LLM Generator ↵ Ollama · qwen2.5:3b ↵ 依據證據與附件原文回答 |  |
| C02 | Step 3 | 保存 Query／Response ↵ 附件 ID・來源・執行耗時 ↵ Memory 相關性分數 |  |
| C03 | Step 3 | Response + Citations ↵ [S] 知識庫來源 ↵ [A] 附件檔名／頁碼 |  |

可一次提供修改：

```text
A06：改成「FTS5 倒排索引；BM25 關鍵字檢索」
B04：改成「混合檢索：HNSW + BM25」
C01：保留模型名稱，增加說明
```
