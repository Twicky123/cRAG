# GitHub 更新方式

這份 cRAG 延伸自原作者 Simon-oid/cRAG；原始 origin 保留不動。使用者的獨立私人儲存庫使用額外的 github 遠端。

使用者在對話說「更新 GitHub」或明確表示要同步最新版本時，代理會檢查變更與敏感資料、執行必要測試、commit，然後 push。無須每次重複確認；不會定時自動上傳。

工作分支可以維持 feature/sqlite-hnsw，遠端主分支為 main：

```sh
git fetch github
git status --short
git diff --check
# 檢查檔案與必要測試後，提交本次變更
git add -A
git diff --cached --stat
git commit -m "更新說明"
git push github HEAD:main
```

推送前確認遠端沒有分歧提交；遇到分歧先整合，不可 force push。只上傳程式、測試、文件、架構圖與實驗紀錄。data/、API key、.env、本機 SQLite、對話紀錄、附件原檔與 cookies 不上傳。

第一次設定需要登入 GitHub。認證保存在 GitHub CLI／作業系統的認證儲存區，不能寫進專案檔案或聊天。儲存庫：https://github.com/Twicky123/cRAG （私人）；推送主分支：main。

本機 Git 已設定 github 遠端及 GitHub CLI 認證 helper，憑證存放於 Windows keyring；不需在聊天貼上 token。原作者 origin 僅供參考原始專案。
