# GPT-OSS 120B／Groq：RAGTruth 同批100筆比較實驗

幻覺判定器已改接 `openai/gpt-oss-120b`（Groq）。本次只替換判定器；cRAG 聊天生成器仍是本機 Qwen，沒有重新生成金融答案。

| 指標 | Qwen2.5:3b 本機基準 | GPT-OSS 120B／Groq |
|---|---:|---:|
| 全部100筆準確度（失敗算未判對） | 18.00% | **77.00%** |
| 有效判定 | 41/100 | **94/100** |
| 判定失敗 | 59 | **6** |
| Precision（限有效判定） | 43.90% | 77.19% |
| Recall（限有效判定） | 100.00% | 91.67% |
| F1（限有效判定） | 61.02% | **83.81%** |
| TP／FP／FN／TN | 18／23／0／0 | 44／13／4／33 |

陽性代表回答包含至少一個幻覺片段。有效判定的 P/R/F1 必須與有效率一起解讀；兩個模型有效判定的分母不同。判定失敗是棄權，不能當作無幻覺或 TN。全部準確度固定以100筆為分母。

## 可比條件

資料是 [RAGTruth 官方公開人工標註](https://github.com/ParticleMedia/RAGTruth)，commit `c103204b9ce28d6bbad859304bf30de72b8ed8fe`。同一100個 response ID、同一100個 source ID、同一完整來源與既有回答、同一 prompt SHA256 `65553cea0b67dd7a70ab82ab607839ad7c5257ba3f15cea15d92b0fe30bc7d50`；人工有幻覺／無幻覺各50筆，QA34、Summary34、Data2txt32。樣本、來源、prompt及原文片段驗證都沒有因結果改動。

只使用官方 test、quality=good，完整輸入上限12,000 UTF-8 bytes，不截斷來源。人工標籤與註解未送入模型，先凍結模型預測，才與人工 labels 計分。官方回答層級標準是 labels 非空即為陽性，包括 implicit_true。沒有依 test 標籤訓練或調整本次 prompt。

## 推論設定與用量

- 模型：`openai/gpt-oss-120b`；Groq HTTPS Chat Completions；無工具、無網路搜尋。
- `temperature=0`、`seed=20261206`、`reasoning_effort=low`、`include_reasoning=false`、嚴格 JSON Schema。
- `max_completion_tokens=2048` 包含內部推理；舊 Qwen 是512輸出tokens、16K context。這是模型與服務設定比較，不能把差異完全歸因於參數量。輸入內容仍逐位元組相同。
- 實際回傳指紋：['fp_02b0d31eca', 'fp_0708ac49a5', 'fp_19b184c447', 'fp_224c8c9c83', 'fp_4140daa9c2', 'fp_4200b3f836', 'fp_4727af4560', 'fp_4a7bb72c24', 'fp_5a93aea882', 'fp_64b2f1c926', 'fp_69334c0be3', 'fp_6b677c2caf', 'fp_803c0ba83d', 'fp_8655ddce88', 'fp_86dc843b12', 'fp_90620edd96', 'fp_9241e9962b', 'fp_93703442d9', 'fp_a655021f7d', 'fp_bb691ea66b', 'fp_c15aa9c1b7', 'fp_c3da0d4bb9', 'fp_c652c0ffaa', 'fp_c800245357', 'fp_c868cf1eaa', 'fp_dee443f41b', 'fp_df9620fe21', 'fp_e1a78f200e', 'fp_e5b4e54fbb', 'fp_f640395b96', 'fp_f73454f048']；Groq 的版本由服務管理，不能保證將來同模型 ID 永遠產生相同結果。
- 本輪100筆用量：input 115,289、completion 30,820、total 146,109 tokens；其中 reasoning 22,709 tokens（已包含在 completion）。另有獨立合成資料連線測試，不計入此100筆成績與用量。
- 限流重試：117次；每筆 token、重試、時間、request ID 與指紋保存於 usage.csv。API key 沒有存入程式、參數、日誌、報告或 Git。
- 100筆呼叫累計 wall time 約 907.4秒，包含免費額度等待；每筆 wall P90 13.498秒。Groq 回報 total_time 的 P90 為 1.209秒，不含本機節流等待；不是整個 cRAG 回答延遲。
- 失敗類型：{'InvalidPrediction': 6}。有效輸出必須具有可逐字定位於原回答的 span；JSON 格式正確仍不保證判定正確。

## 解讀範圍

這是英文、固定100筆、回答層級的幻覺偵測驗證。它不是新生成答案的詞元 Precision／Recall／F1，也不是「錯誤主張數／全部主張數」的 cRAG 主張幻覺率；不能將平衡樣本中的陽性比例視為正式服務幻覺率。

先前 FinanceBench 的6.13%／32.41%／8.98%與78.05%仍是修正前基準，本次沒有重新計算。新生成的 cRAG 回答仍需個別主張標註，人工複核不能由此100筆測試替代。

## PowerShell 重跑

使用已設定的 Windows User `GROQ_API_KEY`；啟動器透過 stdin 傳給 WSL 子程序，不建立金鑰檔：

```powershell
powershell.exe -ExecutionPolicy Bypass -File "C:/Users/bigi9/Documents/Codex/2026-12-05/new-chat/outputs/cRAG-run-groq.ps1"
```

啟動器預設建立新的時間戳記輸出資料夾。若免費額度暫停，使用同一 `-OutputPath` 即可接續已凍結的案例。僅重算本輪結果，不需 key 或模型連線：

```powershell
wsl -d Ubuntu --cd /home/bigi93/projects/cRAG -- python3 bench/run_ragtruth.py --samples 100 --out docs/benchmarks/ragtruth-groq-20261206-100 --score-only
```

測試：`wsl -d Ubuntu --cd /home/bigi93/projects/cRAG -- make test-quality`。
