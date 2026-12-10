# cRAG 可註解系統架構圖

Step 1 只有既有 FiQA 純文字知識庫：Parse → Chunk → bge-m3 → HNSW；Chunk 同時建立 FTS5，查詢使用 BM25。兩種索引存於同一 FiQA SQLite 資料庫。

Step 2 的 PDF／圖片／Markdown 是使用者提問附件，不加入知識庫、不建立附件向量索引。附件主管分派本機 Markdown 或 LlamaParse PDF／圖片解析，Rewrite 協助理解問題，再查詢同一 FiQA。附件原文 [A] 與知識庫證據 [S] 分別保存引用。

Memory cosine 門檻仍為 0.70；主要記憶配額 80%，次要配額上限 20%。這是上下文配額，不是模型 attention 權重。

共 27 個可註解方框；圖上不顯示編號。網頁 http://localhost:8765/system-flow.html 可點選每個元素加註解，再一次送出。JSON、產圖程式、draw.io、SVG、PNG 均同步。

先前 cRAG-live-validation.json 與 cRAG-multimodal-validation.json 是已被本次更正取代的「附件建索引」歷史實驗，不能用來證明現在的附件流程。新流程驗證見 cRAG-attachment-validation.json。

已套用批次 g1gZXfsRQoswuJW4ElR88A 的 14 則註解。FTSS 校正為 FTS5；Graph Indexing 與 FTS5 文字索引分開標示。Memory Prompt 表示記憶上下文模板，並未把歷史內容提升為系統指令。
