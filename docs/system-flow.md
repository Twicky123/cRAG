# 現行架構：FiQA 知識庫＋提問附件

![cRAG 系統架構](images/cRAG-system-architecture.png)

最新圖面已套用批次 g1gZXfsRQoswuJW4ElR88A 的 14 則註解：移除可見編號、更新標籤與顏色，並分開虛實線路徑。RAG 執行方式未變更。

知識庫來源只有既有 FiQA 純文字語料。Step 1 建立同一 SQLite 的 HNSW＋FTS5；查詢使用 HNSW＋BM25。
PDF／圖片／Markdown 位於 Step 2，屬於使用者提問附件。解析與 Rewrite 後協助理解問題，不建立附件索引、不寫入 FiQA。
附件原文 [A] 與知識庫證據 [S] 在 Context Assembly 合併。Memory cosine 門檻 0.70 的主要／次要配額保持 80%／20%。

![現行系統架構](editable-architecture/cRAG-system-architecture-labeled.png)

---

以下為歷史版本，涉及 PDF／圖片／MD 各自建索引的敘述已被上面的架構取代。

# cRAG 目前 RAG 系統完整流程

程式核對日期：2026-12-06。以下描述目前 `/home/bigi93/projects/cRAG` 的實作；評分方案與尚未實作能力另有明確標示。可開啟 `cRAG-system-flow.html` 放大查看五張向量流程圖，或直接查看 SVG；`cRAG-flow-sources/` 保存可重新繪製的 Graphviz DOT。

## 1. 系統總覽

![系統架構設計修訂](editable-architecture/cRAG-system-architecture-labeled.png)

主圖已同步到 2026-12-06 的多模態階層式代理實作；PDF／圖片的真實 LlamaParse 解析、入庫及跨來源問答已驗證。完整新流程與實作限制見 [多模態使用說明](multimodal.md)。以下原本的 FiQA 詳細流程／五張舊圖保留為擴充前參考；網頁目前由 `web/agents.py` 主管分派模態代理，不再僅以原本 `Chat.search_plan` 決定所有文件檢索。原 W_i 分支已實作為 cosine >=0.70 的主要記憶與有限次要脈絡，並記錄分數與配額。

```mermaid
flowchart TD
  A[FiQA 原始文件] --> B[離線切塊與 bge-m3 向量化]
  B --> C[(SQLite：chunks / FTS5 / 持久化 HNSW)]
  U[瀏覽器送出 Query] --> V[HTTP、輸入與對話歸屬檢查]
  V --> L[取得全域生成鎖]
  L --> M[讀取近期四輪與摘要]
  H[(獨立 SQLite 對話庫)] --> M
  M --> S{未摘要舊輪達七輪？}
  S -->|是| T[合併最舊三輪；失敗保留原摘要]
  S -->|否| P[LLM 路由與獨立搜尋句改寫]
  T --> P
  P --> D{需要 FiQA？}
  D -->|是| Q[新 crag query 程序：預設 HNSW + BM25]
  C --> Q
  Q --> K[前三個 chunks；各截至 1150 字元]
  D -->|否| R[組合固定規則、記憶與最新問題]
  K --> R
  R --> G[Ollama qwen2.5:3b 非串流生成]
  G --> W[保存本輪問答、來源與摘要狀態]
  W --> H
  W --> O[瀏覽器顯示回答與可展開來源]
```

本機服務分工：瀏覽器顯示 UI；Python 標準函式庫 HTTP 服務管理對話；C cRAG 程序執行檢索；Ollama 提供 embedding 與生成。網頁目前預設 `hybrid-hnsw`，CLI 單獨執行的預設仍是 `hybrid`（Exact cosine + BM25）。

知識索引 `data/fiqa/fiqa-bge-m3.db` 與對話庫 `data/chat/conversations.db` 是兩個獨立 SQLite 檔案。前者存文件、向量與圖，後者存對話。這不是把聊天歷史寫進 FiQA 的 HNSW 圖。

目前知識庫有 **57,600 份非空文件、61,444 chunks、1,024 維向量**。原 corpus 有 57,638 筆，38 筆空內容未建庫。HNSW meta 實際為 n=61,444、entry slot=3,961、max_level=5、format=1、revision=122,888；這是核對當下的資料值，重新建庫後可能改變。

## 2. 線上每輪對話

![線上詳細流程](cRAG-02-conversation.svg)

1. 使用者輸入 1–1,200 字元。前端處理 Enter / Shift+Enter 與 IME，送出後鎖住本頁的送出與對話切換。
2. 新對話先 `POST /api/conversations` 建立 ID；再 `POST /api/conversations/{id}/turns` 傳入 question 與 mode。既有對話直接使用原 ID。
3. 伺服器驗證本機 Host、POST Origin、JSON Content-Type、body 長度、問題與 mode 白名單。問題不可含 NUL。錯誤回 400 / 403 / 404。
4. 取得 `Chat.slot` 全域非阻塞鎖。同一服務已有生成工作時回 409，沒有排隊。多個 HTTP 連線可接入，但模型任務目前只允許一個。
5. `Memory.read` 用 browser token 與對話 ID 核對歸屬；沒有登入帳號。讀出摘要、covered 與最新四輪未被摘要涵蓋的訊息，另取最多七個最早的未摘要輪，用於判斷是否要壓縮。
6. 若七個未摘要輪已齊，取最舊三輪與既有摘要呼叫模型合併。請求不超過 180 words，生成上限 240 tokens，再截為 1,300 字元。失敗不終止本輪，保留前一摘要及 covered。原始 turns 不刪除。
7. 路由模型使用摘要、近期兩輪、最近金融主題和當前問題，輸出 `needs_fiqa` / `query`。搜尋句要求能獨立理解。混合「記住某資訊＋金融問題」仍應檢索金融部分。
8. 問候、翻譯、格式整理或純對話回憶可以略過 FiQA。規則 fallback 會用代名詞與費用／利息等線索延續最近金融主題；判斷範圍有限，仍可能誤路由。路由呼叫失敗或 JSON 不合法時，退回原問題，或「最近金融主題＋追問」。
9. 需要資料時 `Chat.retrieve` 用 subprocess 執行 C CLI，最多等待 90 秒。query 前置一個空格，避免首字元 `-` 被目前 CLI 當成旗標。不是 shell 字串拼接。
10. CLI 回 JSON 後，Python 建立 S1…S3 與 FiQA corpus ID，每段文字最多 1,150 字元。CLI 的分數不會放入最終 prompt，也沒有在這條路徑以數值分數決定拒答。
11. 依固定次序組合 messages，呼叫 Ollama 最終生成。temperature=0、num_ctx=8192、num_predict=420、stream=false、timeout=120 秒。摘要與路由也使用同一個 qwen2.5:3b，但有各自 prompt 與輸出上限。
12. 建立 details，包含 sources、改寫 query 或 null、mode、prior_turns、uses_summary、duration_ms。此計時從 `generate()` 起算，在 SQLite 保存之前停止，不含瀏覽器網路與繪製，也不等於完整 E2E。
13. `Memory.save` 在同一交易新增 turn，更新 summary、covered、updated；第一輪成功保存時以問題產生對話標題。
14. 送回 201 JSON，前端以 textContent 顯示，來源可展開。finally 釋放鎖；前端解除 busy。回覆非串流，使用者等待完整結果，不是逐字收到 tokens。

失敗處理：檢索／生成失敗或逾時通常回 502，未知或保存錯誤回 500。本輪不保存新的完整 turn；前端顯示錯誤並還原問題。新對話 ID 若已先建立，可能留下尚無 turns 的空對話。沒有自動重試整輪或生成後修正迴圈。

## 3. 離線建庫與圖更新

![離線建庫](cRAG-03-indexing.svg)

入口為 `src/index.c: cmd_index`，不是網頁聊天 API。掃描文字檔、比較 path / mtime / size，未變的來源只更新 seen 標記；`--force` 強制重做。異動來源先刪舊 chunks，再產生新 chunks。

`src/chunk.c: chunk_file` 依純文字段落、Markdown 結構或 HTML 轉文字後的結構切塊。常數雖名為 max_chars，實際以 bytes 操作；預設 2,048 bytes，長段落滑窗重疊 200 bytes。不是每段都固定重疊 200 tokens。這些是程式預設；實驗需另保存實際命令與 chunking 版本。

使用 bge-m3 生成向量，成功後寫入 chunks；過長輸入在符合條件時遞迴細分，最深三層；其餘失敗記錄 dropped。backend 可有批次或 worker 支援，這是能力分支，不代表目前完整 FiQA 建庫一定同時使用所有路徑。

FTS5 trigger 同步文字搜尋索引；chunks 的 INSERT / DELETE / UPDATE trigger 增加 HNSW revision，使舊圖過期。files 的 mtime / seen 標記變化不會單獨使向量圖過期。掃描結束刪除本輪未見的舊來源，提交後呼叫 `store_hnsw_prepare`。

準備圖時，先檢查程序內 cache，再嘗試讀取 SQLite 中同維度、同 revision、同 format 的圖。缺少、過期或圖結構無效時，依目前所有該維度 chunks 全圖重建；資料庫讀取錯誤直接失敗，不把任意 DB 錯誤視作可自動修復。保存與讀取檢查位於 savepoint 內，失敗 rollback。這符合先前採用的「資料變更使圖失效＋重建」策略。

目前 HNSW 的 M=16、efConstruction=200、format=1；第 0 層最多 32 鄰居，上層最多 16。每層鄰居用整數陣列儲存 slot indices，持久化為 links BLOB，並不是每條邊一個鏈結串列節點。

## 4. 查詢、HNSW 與混合排序

![檢索與 HNSW](cRAG-04-retrieval.svg)

| 模式 | 向量分支 | 文字分支 | 網頁是否可選 |
|---|---|---|---|
| cosine | Exact cosine 掃描 | 無 | 是 |
| hnsw | HNSW 近似 cosine | 無 | 是 |
| bm25 | 無，不做 query embedding | SQLite FTS5 BM25 | 是 |
| hybrid-hnsw | HNSW | FTS5 BM25 | 是，網頁預設 |
| hybrid | Exact cosine | FTS5 BM25 | CLI / library 支援，網頁未列入選單 |

除了純 BM25，CLI 先用 bge-m3 向量化 query，再開資料庫。HNSW 每輪新程序需要讀圖；跨程序沿用持久化結構，不沿用前一輪 C 程序的記憶體 cache。載入圖的成本與圖節點數有關，不能當作 O(1) 開啟。

搜尋開始於 entry，從最高層逐層 greedy descent，在第 0 層使用 best-first 搜尋、候選 min-heap、結果 max-heap 與 visited 記錄。`efSearch=min(N,max(128,requested K))`。走訪需要某節點向量時才按 chunk ID 從 SQLite 讀取並快取；廣泛查詢可能逐漸快取大量向量，不能直接推論 HNSW 一定更省記憶體。

混合模式的 pool=`max(20,4×K)`；網頁 K=3，因此 HNSW 與 BM25 各取最多 20 個候選。程式先向量搜尋，再 BM25，沒有並行。以 chunk ID 聯集去重，RRF=`Σ 1/(60+rank)`，取分數最高的三個 chunks；不以原始 cosine 與 BM25 數值直接相加。

目前混合檢索的去重是 **chunk ID**，同來源文件的不同 chunks 仍可同時入選；與評測 MRR / nDCG 的文件級去重是兩件事。沒有 cross-encoder reranker，也沒有摘要壓縮檢索來源；每段只用字元上限截斷。

HNSW 載入／搜尋出錯時這條路徑回錯誤，沒有自動切回 Exact。純向量或混合檢索都不保證人工相關性，也不保證回答一定能從資料中得到答案。

## 5. 記憶、Prompt 與資料模型

![記憶與 Prompt](cRAG-05-memory-prompt.svg)

最終 messages 的實際順序：

```text
system: web/system_prompt.txt（啟動時讀取）
user: 參考 JSON { older_conversation_summary, retrieved_fiqa_passages }
      ↑ 只有 summary 或 sources 至少一項存在時加入
user / assistant: 近期最多四輪，依時間排序
user: 目前最新問題
```

摘要是參考 user 訊息中的資料，不是把歷史轉成 system prompt。近期歷史保留 user / assistant 角色。system 規範語言、短段落、明確格式、不要捏造與金融來源引用；這是模型指令，沒有程式層級保證它完全遵守，也沒有後置內容驗證器。

| 資料 | 內容與責任 |
|---|---|
| chunks | chunk ID、來源路徑、文字、維度、float 向量 BLOB |
| files | 增量索引用 path、mtime、size、indexed_at |
| chunks_fts | FTS5 外部內容索引，文字來源為 chunks |
| hnsw_state | singleton 的目前 revision |
| hnsw_meta | 每個維度的 revision、format、n、entry、max_level |
| hnsw_nodes | dim、slot、chunk_id、level、links BLOB |
| conversations | browser token、title、summary、covered 與 updated |
| turns | 原始 question、answer 與 details JSON；連到 conversation |

browser token 是 HttpOnly、SameSite=Strict cookie；目前單機原型以此隔離對話，不是使用者登入帳號。localStorage 僅記住 active conversation ID，不儲存模型記憶全文。原始問答留在 SQLite，重開同一瀏覽器與來源可回復，換瀏覽器或 cookie 會有不同記憶範圍。沒有跨對話的向量記憶檢索。

## 6. 已存在的另一條 CLI 生成路徑

單獨執行 `crag query ... --generate` 時，C 會使用 `src/query.c` 的 RAG_SYSTEM、產生器、confidence gate 與可選 CRAG_GEN_K。此路徑不使用網頁的對話 SQLite、摘要或 web/system_prompt.txt。

網頁執行 CLI 時沒有加 `--generate`，所以 C 只回傳搜尋 JSON；網頁的生成發生在 Python。不能把 CLI confidence gate 畫成網頁已存在的抗幻覺措施。

## 7. 評分與目前能力的界線

新版評分只有三個面向：答案詞元 P/R/F1 與檢索 MRR/nDCG；延遲 P90/P95/P99 與資源紀錄；幻覺率。規則在 `cRAG-evaluation.md`。尚無自動評分 API、judge worker、分項計時與線上評分儀表板，圖中也沒有把它們畫成已實作。

目前沒有：跨對話個人向量記憶、語意重排模型、生成後事實驗證器、可靠的自動幻覺偵測、公開帳號認證、伺服器工作佇列、串流 tokens 或 TTFT。這份圖不新增以上能力。

已有獨立 ANN benchmark，量測固定向量下 Exact 與 HNSW 的延遲、ANN Recall、Peak RSS；它不包含 embedding、路由或生成，也不等於整體對話品質。P90 新一輪測試尚未執行。

已知文字限制：先前完整 FiQA 檢查發現少數 chunks 的 UTF-8 開頭切割問題（8/61,444）；web 讀 CLI 輸出時使用替換解碼。此輪未重切塊或重建 embedding，回答評測時需記錄這個資料品質限制。

## 8. 實作對照

| 程式位置 | 主要函式／行為 |
|---|---|
| web/app.js | 建立／讀取對話、送出、busy 狀態、純文字與來源呈現 |
| web/server.py | Handler.route、Memory.read/save、Chat.search_plan/retrieve/generate |
| web/system_prompt.txt | 網頁對話固定規則 |
| src/index.c | cmd_index、增量掃描、刪舊 chunks、embedding、準備圖 |
| src/chunk.c / include/chunk.h | 文件切塊與預設大小、重疊設定 |
| src/query.c | CLI 參數、query embedding、搜尋模式與獨立 --generate |
| src/store.c | chunks / FTS5、Exact、BM25、search_hybrid 的 RRF |
| src/store_hnsw.c | schema / triggers、load_graph、ensure、rebuild、save_graph |
| src/hnsw.c / include/hnsw.h | 陣列鄰居、分層搜尋、lazy vectors、建圖與參數 |
| src/lib.c / python/crag | 已存在的 library / Python binding；網頁目前使用 CLI subprocess |

附帶 `cRAG-source-snapshot.json` 保存這些來源的 SHA256 與資料庫統計，方便日後核對圖對應的版本。未包含私人對話內容。


## 9. 標籤與可編輯格式

主圖有 28 個固定編號方框；A16 為 HNSW＋FTS5 建索引，A06／A13／A14 為文字／PDF／圖片索引，B11–B13 為專責檢索代理。可在 `/system-flow.html` 點選元素加註解，再一次送出。

`editable-architecture/` 提供原生 `.drawio`、可編輯文字 SVG、集中標籤 JSON、批次意見表、產圖程式與使用說明。可用編號一次提出多項修改，或修改 JSON 後重新輸出所有格式。
