# cRAG 評分規則：三個面向

## 已完成的受控評測

FinanceBench 固定抽樣50題已完成，詳見 [完整成績與重跑方式](benchmarks/quality-20261206-50/README.md)。詞元Precision6.13%、Recall32.41%、F1 8.98%；本機HTTP P90 4.682秒；模型輔助主張幻覺率64/82=78.05%。16題無可驗證主張記N/A。只使用公開證據頁，結果不是正式FiQA答案品質，也未經人類財務專家複核。

更新：2026-12-06。依使用者提供的六張指標截圖整理。只有「生成結果的準確度」、「延遲與效能」、「抗幻覺能力」三個頂層面向。評分執行器與逐題資料已建立；FinanceBench 舊結果是預設檢索修正前基準。

## 1. 生成結果的準確度

### 1.1 答案詞元 Precision、Recall、F1

以生成答案與人工參考答案的詞元多重集合計算，重複詞元的出現次數也納入：

```text
TP = Σt min(count_generated(t), count_reference(t))
FP = 生成答案詞元數 − TP
FN = 參考答案詞元數 − TP
Precision = TP / (TP + FP)
Recall    = TP / (TP + FN)
F1        = 2 × Precision × Recall / (Precision + Recall)
```

Precision 衡量生成內容中有多少詞元能對上參考答案；Recall 衡量參考答案有多少詞元被覆蓋；F1 平衡兩者。例如生成詞元 `[emergency, fund, cash]`、參考詞元 `[emergency, fund, cash, reserve]`，TP=3、FP=0、FN=1，Precision=1、Recall=0.75、F1≈0.8571。

每題先計分，再對題目做 macro average。多個合法參考答案時，選 F1 最高的一組，Precision 和 Recall 也必須取同一組；不得把不同參考答案的最佳分數拼接。以語言、題型與檢索模式分組呈現。

重要限制：這是詞元重疊，不能直接證明語意等價或事實正確。「有沒有」或數字的少量變化可能讓意思完全相反，卻仍得到高 F1；正確的同義改寫也可能分數偏低。因此只用作答案匹配，事實與證據支持交由第三面向評估。

英文 HotpotQA 使用其[官方 evaluator 的正規化與 token 計法](https://raw.githubusercontent.com/hotpotqa/hotpot/master/hotpot_evaluate_v1.py)。中文使用固定版本斷詞器；若採逐字評分，欄位必須命名為 char Precision / Recall / F1，不能與英文 token F1 混報。數值、百分比、年份、否定詞必須保留。一般題沒有詞元重疊或生成為空時 P/R/F1 記 0；空的參考答案視為資料錯誤。特殊 yes/no/noanswer 題遵循所選資料集官方判定。

### 1.2 檢索階段的準確度診斷：MRR@10、nDCG@10

這兩項保留在本面向下，評估送給 LLM 的資料排序，與生成答案的 P/R/F1 分欄呈現。

```text
RR@10(q) = 1 / 第一份相關文件的排名；前 10 份無命中時為 0
MRR@10   = (1/N) × Σq RR@10(q)
DCG@10   = Σi=1..10 (2^rel_i − 1) / log2(i + 1)
nDCG@10  = DCG@10 / IDCG@10
```

MRR 反映第一份相關文件出現得多早；nDCG 反映相關文件在前列的排序。兩者都越高越好。IDCG 由該題所有已標記文件的理想前十名產生。若 IDCG=0，該題記 N/A 並列出數量，不用沒有正相關標籤的題目稀釋平均值。

目前 FiQA test 有 648 題、1,706 筆正相關標記。標籤單位是文件，cRAG 傳回 chunks：評測時各模式固定取 100 個候選 chunks，以來源檔名還原 corpus ID，同一文件保留最早出現的 chunk，去重後取前十份文件。這是評測設定；網頁目前實際只取三個 chunks，兩者須分開記錄。未標記文件依標準 qrels 評分按零相關處理，不代表已被人工判定不相關。

FiQA 為二元相關標記，nDCG 在這份資料中衡量相關與不相關的排序；若使用有等級標籤的資料，才會反映更細的相關性差異。依 [BEIR 指標說明](https://github.com/beir-cellar/beir/wiki/Metrics-available) 實作並固定版本。

可用資料：現有 [FiQA / BEIR](https://github.com/beir-cellar/beir) 適合 MRR / nDCG；[HotpotQA](https://hotpotqa.github.io/) 提供短答案與 supporting facts；[FinanceBench](https://github.com/patronus-ai/financebench) 公開 150 題人工答案與證據，適合金融領域，但完整敘述的詞元分數須搭配證據核對。FinanceBench 端到端測試需要對應財報索引，不能直接拿問題查目前 FiQA 索引後當作有效跨系統比較。

## 2. 延遲與效能

主要使用先前指定的 P90，同時補列附件要求的 P95、P99：

```text
將 N 個延遲樣本由小到大排序為 x[1..N]
Pp = x[ceil(p × N)]，p ∈ {0.90, 0.95, 0.99}；索引從 1 起算
```

越低越好。百分位數描述分布尾部，P99 也不是實際最大延遲。每一欄都附樣本數、重複次數、並行數與失敗數；小樣本的 P99 非常不穩定。單一結果欄不混合不同資料規模或不同檢索模式。

量測邊界：

| 欄位 | 起點 → 終點 | 說明 |
|---|---|---|
| retrieval_warm_ms | 已開啟索引與首次查詢後，開始搜尋 → Top-K 結果完成 | engine 暖查詢；不含 embedding、LLM 或程序啟動 |
| open_first_search_ms | 開啟資料庫前 → 首次搜尋結果完成 | 包含 HNSW 圖載入，OS page cache 是否已暖須註明 |
| retrieval_subprocess_ms | Python 啟動 crag 前 → JSON 讀取完成 | 含新程序、query embedding、開 DB、圖載入與搜尋 |
| response_e2e_ms | 瀏覽器送出訊息 → 回答完整呈現 | 含可選摘要、路由、檢索、生成、儲存與傳輸 |

保留原先要求的搜尋程序 Peak RSS（MiB）作為資源成本紀錄，與 Ollama RAM / VRAM 分開。若量測到實際 RSS，記錄單位與量測工具；沒有量測時填未測，不推算。目前 `duration_ms` 是 Python `generate()` 開始至模型完成後、存入資料庫之前的耗時，不能直接標為瀏覽器端到端延遲。現有非串流回覆沒有 TTFT，故不列為本輪評分指標。

固定 corpus、chunking、embedding、模型 digest、prompt hash、K、M、efConstruction、efSearch、候選數、硬體、CPU affinity、暖機與並行策略。冷啟動和暖查詢分開；不同模式交錯執行多次，保留每次原始延遲。以前 P50 結果是歷史紀錄，不覆寫；若由舊 CSV 重算百分位數，標為舊資料重算，不能稱為重新測試。

## 3. 抗幻覺能力

依附件使用 **Hallucination Rate（幻覺率）**，越低越好：

```text
Hallucination Rate = 不受支持、捏造或與證據矛盾的原子主張數 / 全部生成的可驗證原子主張數
```

把回答切成可獨立驗證的主張；逐項記錄回答原文片段、對應文件、證據片段與判定理由。分母使用同一份可驗證主張清單，避免用問候、主觀意見或重複句灌大分母。這是對附件 Total Claims Generated 的可執行化定義。

標註為 supported、contradicted、unsupported、unverifiable。contradicted / unsupported 納入分子；unverifiable 分開記錄與人工裁決，不能自動當 supported。若仍有未裁決主張，該題最終幻覺率暫不定值。只有拒答或沒有可驗證主張時記 N/A，保留該題答案分數，不能因為不回答而得到零幻覺的好成績。報告每題平均與 pooled claim rate，兩者名稱分開。

必須保留實際送入模型的文件版本：cRAG 目前每個來源最多只傳入 1,150 字元，評分不能拿模型沒看到的完整文件替它補證據。引用 `[S1]` 的形式存在，並不代表該來源真的支持主張。金融數字、單位、年份、因果推論與否定關係需要逐一核對。

2026-12-06 起，只有明確問候與純翻譯跳過檢索；其他問題預設查詢 FiQA。對話記憶內容仍依當輪合法可用的使用者訊息與記憶檢查；不能因為未檢索就判為幻覺，也不能把模型過往自己的錯誤當作證據。金融 RAG 主張以當輪檢索內容為主要依據；外部已知事實與當輪證據不足分開記錄。

可用 [RAGTruth](https://github.com/ParticleMedia/RAGTruth) 的人工幻覺片段標記校驗評審；它標的是既有模型回答，不會替 cRAG 新回答自動提供 gold label。[FinanceBench](https://github.com/patronus-ai/financebench) 的人工答案與證據適合金融核對；[RGB](https://github.com/chen700564/RGB) 可提供雜訊、證據不足與反事實情境。新增的模型回答仍需人工標註，或使用固定獨立評審並抽樣人工複核，標示評審版本與不確定案例。

### 共用紀錄與範圍

每輪保存設定、逐題原始結果、逐次時間、主張標註與彙整表；包含資料來源與版本、query ID、reference answer、retrieved document/chunk IDs、模型真正看到的 passages、完整回答、各指標、失敗狀態。多輪題保留歷史、summary 與 memory 範圍，避免無法重現。

移除先前的指令遵循 / IFEval、EM、BLEU、ROUGE、語意相似度、獨立引用分數及獨立拒答分數等評分項。詞元 Recall 不等於文件 Recall，舊 ANN Recall 也不列入新版評分。歷史 benchmark 檔案保留作為實驗紀錄。

三個面向分開報告，不硬合成單一總分；缺乏標籤或尚未執行者顯示「未測」，不預填 0。

## RAGTruth 判定器驗證（2026-12-06）

詳見 [盲測報告](benchmarks/ragtruth-20261206-100/README.md)。100筆測試的全部準確度18.00%、有效輸出率41.00%；有效判定的幻覺偵測F1為61.02%。這是第三面向內的評審驗證，不是新增評分面向，也不是生成回答的幻覺率。

## GPT-OSS 120B 判定器比較（2026-12-06）

[同批100筆盲測報告](benchmarks/ragtruth-groq-20261206-100/README.md)：Groq整體準確度77.00%，有效判定94/100，有效F1 83.81%。這是第三面向中的判定器驗證，不替代cRAG新回答的主張標註。


## FinanceBench150 snapshot — 2026-12-10

Full public150 generated with currentQwen+cRAG;150/150 retrieved sources. Codex-assisted reference classification:37correct,79incorrect,34failed-to-answer;accuracy24.67%. TokenP/R/F1=10.50%/47.47%/14.54%;HTTPP90=5.637s. Controlled168 evidence pages/415chunks, not full-report reproduction.

Hallu reviewer processed96cases;92passed format checks,4excluded,54pending. A spot check found pure input-availability refusals counted as factual claims. Formal hallucination rate is withheld (null);raw model-label ratio118/345=34.20% is unvalidated. FurtherAPI calls stopped;raw outputs and18 correctness-review flags retained. See [snapshot report](benchmarks/financebench-qwen-20261210-150/README.md).
