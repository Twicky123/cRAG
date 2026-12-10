# cRAG 生成品質評測

評測時間（Asia/Taipei）：2026-12-06 17:52。模型 qwen2.5:3b；bge-m3；HNSW＋BM25；temperature=0；每題獨立對話；並行數1；每題執行1次。FinanceBench 公開150題中固定種子20261206抽樣50題，domain-relevant17題、metrics-generated17題、novel-generated16題。

| 面向 | 指標 | 結果 |
|---|---|---:|
| 生成結果準確度 | Precision（逐題詞元分數平均） | 6.13% |
| 生成結果準確度 | Recall（逐題詞元分數平均） | 32.41% |
| 生成結果準確度 | F1（逐題F1平均） | 8.98% |
| 延遲與效能 | 本機HTTP回答P90 | 4.682秒 |
| 延遲與效能 | P95 / P99 | 6.034 / 20.099秒 |
| 延遲與效能 | HTTP請求失敗 | 0 / 50 |
| 延遲與效能 | 評測Python程序峰值RSS | 37.92MiB |
| 抗幻覺能力 | 模型輔助裁決的幻覺率 | 78.05%（64/82） |

## 公式與計分方式

TP 為生成答案與人工參考答案之詞元多重集合交集數；FP 為多出的生成詞元；FN 為遺漏的參考詞元。Precision=TP/(TP+FP)，Recall=TP/(TP+FN)，F1=2PR/(P+R)。每題先計算，再取50題平均；F1不是用兩個平均值重新計算。完整回答參與計分，僅移除[S1]/[A1]等引用標記，不抽取最好看的短答案。

英文詞元採NFKC、大小寫正規化與英文詞／數字／貨幣／百分比符號；保留正負號與小數，正規化千分位及小數尾零。這些是字面重疊分數，不能當成語意或財務事實正確率。多個參考答案時使用F1最佳的同一組P/R/F1；空白／失敗回答記0。

幻覺率=(unsupported+contradicted)/全部可驗證原子主張。此次逐項裁決82項：supported 18、unsupported 52、contradicted 12。16題沒有可驗證主張，逐題幻覺率為N/A，並不視為零幻覺；它們仍保留在答案分數分母。

裁決由獨立於受測qwen2.5:3b的Codex進行模型輔助核對，未經人類財務專家複核。只使用最新問題(Q)明確給定的資訊與模型實際看到的[S]片段；不使用人工參考答案或未檢索完整頁面事後補證據。supported/contradicted保留逐字引文與理由。程序性請求、意圖、純限制性拒答及明示假設的示例輸入不當成事實主張；以公司實際結果形式收尾的假設數字仍計入。

百分位使用nearest rank，排序後第ceil(p*N)筆。HTTP時間包含主管規劃、查詢embedding、檢索、生成、保存問答與JSON傳輸；不包含建索引與瀏覽器畫面渲染。RSS只含評測Python/HTTP程序，不含Ollama模型RAM/VRAM或C子程序峰值，不能當成整套系統記憶體。

## 實際發現

50題只有5題啟動檢索，45題略過。多題直接要求使用者提供財報；也有回答使用假設數字，最後將其寫成公司的真實結果。有檢索的案例仍發生年度／行項／單位及算術錯讀。

例如一題將2735.0-27.7算成2697.3（應為2707.3）；另一題把財報的技術開發費用當成D&A；另一題將2016年COGS17405誤讀為20405。這些例子均可在私有回答／引用／裁決台帳重查，未修改生成答案。

## 評測範圍與檔案

語料為官方150題公開標註所附的168個去重證據頁，共415 chunks，不是完整財報集。這是目前cRAG程式在FinanceBench證據頁語料上的受控評測，不是正式FiQA答案準確度。正式FiQA維持57600個文件、61444 chunks及原索引版本。

summary.json為總結，cases.csv保留每題TP/FP/FN、P/R/F1、耗時與主張數，claims.csv保留主張、標籤、理由與來源ID；metadata.json記錄資料／模型／程式雜湊與樣本ID。含完整來源的審計台帳僅存於已忽略的data/evaluation/runs/quality-20261206-50。

資料來源：https://github.com/patronus-ai/financebench 。官方SHA256：a5a2aa673e573e55675fc3c0f9aa38c1cf59d2abc91edb077534f71f10a71877。

## 重跑指令（PowerShell）

```powershell
wsl -d Ubuntu --cd /home/bigi93/projects/cRAG -- make test-quality
wsl -d Ubuntu --cd /home/bigi93/projects/cRAG -- python3 bench/run_quality.py --samples 50 --out docs/benchmarks/quality-new-run
```

新產生的回答需獨立核對主張；不能套用不同回答的舊裁決。這一輪完整裁決已保存，可不重跑模型直接驗算：

```powershell
wsl -d Ubuntu --cd /home/bigi93/projects/cRAG -- python3 bench/run_quality.py --samples 50 --out docs/benchmarks/quality-20261206-50 --judgments data/evaluation/runs/quality-20261206-50/judgments.jsonl --score-only
```
