# cRAG 多模態階層式代理擴充設計

狀態：使用者已同意採 LlamaParse。2026-12-06 已完成第一版實作與本機端到端驗證；本文件保留原設計與後續項目，實際流程、順序及已知限制以 `cRAG-multimodal-usage.md` 為準。真實雲端 API 尚待設定 key 後驗證。

## 目標與第一版範圍

支援上傳 PDF、PNG、JPG/JPEG、Markdown。原始檔、解析結果、改寫結果分開保存。沿用 C cRAG 的 HNSW、FTS5/BM25 與 RRF；新增 Python 入庫與代理編排模組，不另換向量資料庫。

第一版以 OCR、文件結構、表格與圖片描述等文字表示檢索圖片證據，提供原始圖片引用；這和 CLIP 等共同視覺向量空間的直接跨模態檢索不同。只有 OCR 的解析結果，不能宣稱模型已理解整張圖片；視覺描述需解析服務的 VLM 能力，無法解析時明確回報。

## 解析 API 選擇

- 建議：LlamaParse 雲端 API，現行 Free 方案每月 10,000 credits；依解析 tier 與功能扣額度，並非固定 10,000 頁。需使用者自行在環境變數設定 `LLAMA_CLOUD_API_KEY`，不把 key 寫進前端、圖面或 Git。PDF／圖片會送往該服務。前端上傳處明示選定的解析服務。
- 替代：Docling Serve 本機 HTTP API，無 API 呼叫費用，需部署解析服務、下載 OCR／VLM 模型並負擔本機資源。一般 OCR 與圖片描述應分別設定。
- Markdown 本機處理，不因解析 Markdown 消耗雲端額度。Rewrite 與代理推理沿用本機 Ollama。

## Step 1：入庫

1. Ingestion Supervisor 驗證檔案大小、實際格式與副檔名，產生不含使用者路徑的 document_id，以目前 browser owner 隔離檔案與索引。
2. 分派 Markdown Parser、PDF Parser Agent 或 Image Parser Agent。PDF／圖片呼叫選定 API；API 非同步工作記錄 provider_job_id，限時輪詢，保留 queued／parsing／rewriting／indexing／ready／failed 狀態。
3. 統一解析成 EvidenceBlock：`document_id, block_id, source_type, kind, page, heading, text, asset_id`。kind 區分文字、表格、圖像；缺乏原始定位時不杜撰頁碼。
4. Rewrite Agent 清理斷行、補足段落主詞與結構，保留名稱、數值、否定與單位，不補寫來源未提供的事實。保留 original_text 與 rewritten_text，保存模型／prompt 版本。改寫失敗保留原解析文字並標示狀態。
5. 依標題、頁面與表格邊界切塊；避免把表格拆到失去欄名。原始證據與檢索用改寫文字保持一對一或可回溯映射。
6. 用 bge-m3 嵌入可檢索文字。依來源建立分開的 Text、PDF、Image HNSW＋FTS5 索引；FTS5 索引可包含原文與改寫文字。既有 FiQA 索引保留，不重新改寫 57,600 份文件。
7. 文件新增／異動先建置新版本，成功後切換；只重建受影響分區的 graph。解析、改寫或 embedding 失敗不讓半成品成為 ready，也不破壞原可用版本。

## Step 2：階層式多代理檢索

- Retrieval Supervisor 接收問題、必要對話記憶與可用資料源目錄；進行 Query Rewrite、代名詞解析與子問題拆解。以受驗證 JSON 計畫選取文字、PDF、圖片代理，第一版最多三個代理任務，每個代理最多一個子問題。單純問候／對話回憶可以略過檢索。
- Text Retrieval Agent 只能查 FiQA 與該使用者的 Markdown 索引；PDF Retrieval Agent 查 PDF 頁面／表格索引；Image Retrieval Agent 查圖片 OCR／描述索引。每個代理具有固定 prompt 與工具範圍，不能執行任意模型產生的程式或遞迴呼叫其他代理。
- 各代理將子問題嵌入後，分別使用 HNSW＋BM25/RRF，回傳候選 Evidence、引用 ID 與簡短判讀；不直接產生最終回答。保留既有 HNSW、Exact、BM25 模式做對照。
- Evidence Coordinator 依排名進行跨代理 RRF，按證據 ID 去重並限制 context 預算；不直接加總不同索引的原始分數。只允許回傳本次實際檢索到、且屬於該 owner 的引用 ID。
- 單一代理逾時可回傳部分結果與缺失狀態；全部失敗回檢索錯誤。未被執行、失敗及沒有找到證據必須區分。

## Step 3：生成與記錄

固定 System Prompt、原始證據、對話記憶與最新問題分清楚傳入。文件與模型改寫是參考資料，不具有 system 指令權限。最終生成依原始證據作答，顯示文件名、PDF 頁碼與原始圖片／段落連結；不讓 Rewrite 取代事實來源。

保存 supervisor 計畫、各代理狀態與耗時、檢索候選數、改寫耗時、生成耗時、總耗時。後續評測仍依原先三面向：準確度、延遲與效能、抗幻覺能力；統計 P90/P95/P99，不把新增代理視為必然加速。

前次架構圖中的記憶重新切塊與 W_i 是既有待實作設計，本次不因換圖而宣稱它已完成。若需同步實作這部分，應納入另一項明確驗證的變更。

## 預計修改位置

| 檔案 | 職責 |
|---|---|
| `web/server.py` | 接上文件工作 API、owner 檢查與主管代理，保留現有對話／圖面註解 API |
| `web/documents.py`（新增） | 文件目錄、來源定位、狀態與版本、使用者分區 |
| `web/parsers.py`（新增） | Markdown、本次選定的 PDF／圖片 API adapter、格式與錯誤處理 |
| `web/ingestion.py`（新增） | Rewrite、切塊、embedding、分區建庫與成功後版本切換 |
| `web/agents.py`（新增） | Supervisor、三個專責代理、Evidence Coordinator 與執行預算 |
| `web/index.html`, `web/app.js`, `web/app.css` | 沿用目前畫面加入上傳、工作狀態、資料源選擇、來源預覽 |
| `web/system_prompt.txt` | 擴充多來源引用與資料不足時的回答規則 |
| `web/test_documents.py`, `web/test_parsers.py`, `web/test_agents.py` | 文件隔離、真實格式驗證、API 契約、分派與失敗行為 |
| `docs/system-flow.md`, `docs/editable-architecture/`, `web/diagram-scene.json`, `web/review-architecture.png` | 同步可標註架構圖及實作／設計狀態 |

介面草案：`POST /api/documents` 建立文件工作；`GET /api/documents` 與 `GET /api/documents/{id}` 取狀態；`GET /api/documents/{id}/original` 下載自己擁有的原檔。沿用 `POST /api/conversations/{id}/turns`，增加可選資料源範圍，不讓客戶端直接指定資料庫路徑或任意 URL。

## 驗收與未配置行為

使用小型公開／人工合成的 Markdown、文字 PDF、掃描 PDF、圖片各一份，檢查原文與改寫可回溯、頁碼與原檔引用正確、三種代理能依問題選派、重啟仍可查詢、其他 browser 無法取得文件。用假的解析 API 測試錯誤、逾時、429、額度不足與 malformed response；真實 API 冒煙測試另行記錄，不把模擬測試算作外部整合驗證。

未設定雲端 API key 或本機解析服務不可達時，PDF／圖片工作顯示明確設定錯誤，Markdown 與原 FiQA 仍可用。系統不自動改用付費服務，不靜默把未解析檔案標為完成。

## 官方資料

- LlamaParse 方案與免費額度：https://www.llamaindex.ai/pricing
- LlamaParse REST：https://developers.llamaindex.ai/llamaparse/parse/guides/api-reference/
- LlamaParse 圖表／圖片輸出：https://developers.llamaindex.ai/llamaparse/parse/features/charts-and-figures/
- Docling Serve：https://github.com/docling-project/docling-serve
- Docling API 參數：https://github.com/docling-project/docling-serve/blob/main/docs/usage.md
