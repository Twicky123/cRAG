# cRAG Studio

本機 FiQA 網頁對話介面。Python 只使用標準函式庫，瀏覽器透過同一個本機服務存取 cRAG 與 Ollama。

在 WSL Ubuntu 終端執行：

```bash
cd /home/bigi93/projects/cRAG
ollama list
python3 web/server.py --port 8765
```

`ollama list` 應列出 `bge-m3` 與 `qwen2.5:3b`。若 Ollama 尚未執行，可在另一個終端啟動 `ollama serve`。Windows 瀏覽器開啟 <http://localhost:8765/>。維持服務終端執行，按 Ctrl+C 可停止。若連接埠已被使用，在 `--port` 指定其他埠，瀏覽器使用相同埠。

預設搜尋資料庫是 `data/fiqa/fiqa-bge-m3.db`，對話歷史另存 `data/chat/conversations.db`。使用同一網域、埠與瀏覽器設定檔可重新開啟對話。新對話有獨立記憶。可用 `--db` 與 `--memory` 指定不同的檔案。

每次成功回覆將問題、回答與檢索資料存入 SQLite。近期四輪以訊息角色傳入模型。未摘要歷史達七輪時，將較早三輪合併至既有摘要，原始對話仍可查看。模型先判斷問題是否需要 FiQA。需要時依對話改寫為獨立搜尋句，再交由 cRAG 檢索。問候、翻譯、格式整理與對話回憶可直接回答。

回覆規則放在 `web/system_prompt.txt`，啟動時讀取。摘要與文件內容以參考資料傳入，最新問題使用獨立訊息。輸出規則採用重點先說、步驟編號與短清單，同時保留使用者指定的格式。參考 [i-have-adhd](https://github.com/ayghri/i-have-adhd) 和 [W3C 認知無障礙內容指南](https://www.w3.org/WAI/WCAG2/supplemental/objectives/o3-clear-content/)。

首頁動畫依使用者提供的皮克敏影片截圖繪製：紅、岩石、黃三隻起初往左；白、紫、藍、冰四隻起初往右，兩隊各搬一顆果實，接觸邊界後折返。角色含頭頂葉子的高度是方框內部高度的四分之一。使用 Canvas 程式繪製，無外部圖片或動畫套件。可用動畫下方的按鈕暫停或播放；系統設定減少動態效果時預設靜止。

輸入框下方「評測規則」開啟 <http://localhost:8765/evaluation.html>，只保留三個面向：生成結果的準確度（詞元 Precision / Recall / F1；檢索診斷 MRR / nDCG）、延遲與效能（P90 / P95 / P99 與資源紀錄）、抗幻覺能力（Hallucination Rate）。完整規則見 `docs/evaluation.md`。尚未實作新的自動評分執行器或產生本輪成績，P90 重測待下一輪執行。

「系統流程圖」開啟 <http://localhost:8765/system-flow.html>，提供總覽、線上對話、離線建庫、HNSW / RRF、記憶 / Prompt 五張 SVG，可放大與捲動。詳細實作對照見 `docs/system-flow.md`；圖中只把目前已實作的處理畫成現行流程。

網頁只接受本機迴圈位址。瀏覽器透過本機 cookie 取回對話。這個模式適合單機原型，跨裝置或公開存取需要另外設計登入與部署。

記憶與隔離測試可用 `python3 -m unittest discover -s web -v` 執行。


## 多模態擴充（2026-12-06）

已加入 PDF／PNG／JPG／Markdown 上傳與階層式代理。Markdown 可直接用，PDF／圖片須設定 `LLAMA_CLOUD_API_KEY` 後重啟。完整啟動步驟、實際資料流、測試與限制見 [多模態說明](../docs/multimodal.md)。主流程圖仍可逐元素註解；原五張 FiQA SVG 是擴充前參考。
