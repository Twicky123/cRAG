# cRAG：知識庫與提問附件

## 資料邊界

知識庫資料來源為既有 FiQA 純文字語料。HNSW 與 FTS5/BM25 查詢同一份 FiQA SQLite。PDF、圖片、Markdown 是使用者提問附件，不會建圖、建立向量資料庫或寫入 FiQA。

附件由主管依型別分派解析：Markdown 留在本機；PDF／PNG／JPEG 透過已設定的 LlamaParse API key 送到雲端。Ollama Rewrite 整理解析文字，主管結合問題、附件與相關記憶，最多產生三個子查詢，皆查詢既有 FiQA。只需摘要附件時可以略過知識庫檢索。

## 操作

1. 在原本設定 API key 的 PowerShell 視窗啟動服務：
   `wsl -d Ubuntu --cd /home/bigi93/projects/cRAG -- python3 web/server.py --port 8765`
2. 開啟 http://localhost:8765/。
3. 按「附加檔案」，上傳後自動選取為本次附件，等待「可附加」。可取消勾選或選取先前上傳檔案；每題最多三份。
4. 輸入問題並送出。成功後清空本次選取；未選取的舊附件不會自動帶入新問題。
5. 展開來源可查看 [A] 附件片段與 [S] FiQA 證據。問答、附件 ID 與來源保存在對話紀錄；後續可參考相關問答記憶，但若需再次讀取附件原文，請重新勾選附件。

單檔上限 10 MiB；PDF 最多解析前 100 頁。模型每次最多納入附件原文共 6,000 字元，按選取檔案平均分配。超出時回傳 truncated 與省略片段數，回答必須說明範圍，不能宣稱已讀完整文件。此版對圖片使用 OCR／文字化，不是影像向量檢索。

上傳原檔及解析結果保留在 data/documents，僅供同一瀏覽器權限存取與重新附加，這是附件暫存／紀錄，與知識庫不同。先前誤建的附件索引檔保留作復原用途，現在程式不會讀取或更新它們。

API 沿用 /api/documents 處理附件；POST /api/conversations/{id}/turns 新增 attachment_ids 陣列。舊的 scope=documents 已停用；all/fiqa 均只查 FiQA。API key 只從服務程序環境變數讀取，不寫入文件或網頁。
