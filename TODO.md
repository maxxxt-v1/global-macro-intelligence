# 觀局交付項目

- [x] 靜態 Dashboard：暖白底與深墨綠報刊風，手機單欄、電腦分區，按「文、體、藝、醫、科、經、Fashion」顯示卡片；每條附繁體中文標題、摘要、1–10 評分、日期、原文連結與「官方權威媒體」或「社交媒體熱話」。正常至少 7 分、每領域最多 Top 2；空分類才使用 5–6 分備援。
- [x] Python 雙軌採集：涵蓋 Reuters、BBC、Nature 醫學、全球與香港／亞洲財經、政府政策、文化藝術和體育 RSS／Google News RSS；採集多地區 Google Trends、Reddit、Hacker News、YouTube 可用官方接口。標示各來源狀態，不繞過封鎖，不把多地區樣本稱為全球完整榜單。
- [ ] AI 編輯遠端日更：程式只讀 `OPENROUTER_API_KEY`，免費模型驗證、備援、七領域評分、繁中轉換和保守降級均已完成；但 GitHub Actions Secret 尚未寫入，因此最新遠端 run 顯示 `needs_key`、0 張 AI 卡片。不得把本次成功的 Pages deploy 說成已完成 AI 日更。
- [x] 財團透視：涉及商業、零售、醫療、科技或地產必須顯示「背後勢力／母公司」及「微動作資本意圖」。追查控制鏈並附來源、日期和證據；一般投資方不可當母公司。未確認時明確標示，意圖推論與已披露事實分開。
- [x] 免費獨立架構：GitHub Actions 每日香港 08:00（UTC 00:00）執行 Python，自動產出靜態網站並 deploy GitHub Pages，不依賴 Manus 訂閱或付費伺服器；有 timeout、有限重試、故障狀態、去重及歷史資料。
- [x] 實測與教學：提供完整程式碼、架構、檔案結構、RSS 逐項實測、模型目錄與 API 推理測試的真實結果，以及極簡繁體中文 README 教學：免費 GitHub 公開 repo、Secrets OPENROUTER_API_KEY、開啟 GitHub Pages、手動 Actions 執行與故障排查。說明免費服務政策和排程非永久或準時保證。
- [x] 正式 Pages 部署：公開 repo、GitHub Actions source、workflow `#6` 的 `collect-build` 與 `deploy` 均成功；正式 URL 已實測 HTTP 200。AI Secret 仍是唯一未完成的遠端設定。
- [x] 完成一次唯讀整合檢查並修正具體問題，保存 checkpoint 與可下載源碼封裝。

## 最新驗收結果（2026-12-09）

- Workflow run `#6`：[`48220922308`](https://github.com/maxxxt-v1/global-macro-intelligence/actions/runs/48220922308)，commit `e84d0e5`；`collect-build` 與 `deploy` 均成功。
- 正式 Pages：<https://maxxxt-v1.github.io/global-macro-intelligence/>，HTTP 200，頁面標題為「觀局 Macro Intelligence｜每日情報報刊」。
- 遠端日誌明確記錄 `OPENROUTER_API_KEY:` 空值、`AI status: needs_key; chat attempts: 0`，所以最新頁面是無金鑰保守降級的 0 卡片版本；需在 GitHub Settings → Secrets and variables → Actions 新增同名 Secret 後，再手動重跑 workflow。
- 本機已完成完整採集實測：112 條候選，7 個 AI 批次 6 個成功，產生 5 張真實 partial 卡片；這證明程式可運作，不代表 GitHub Actions 已取得金鑰。
- 47 個來源已全部進入採集檢查。上一輪 45 個來源的檢查結果為 28 個正常、兩個失敗、六個陳舊、九個需要額外金鑰；不是所有來源均可無憑證正常使用。Reddit／YouTube 仍需各自獲准的可選憑證。
