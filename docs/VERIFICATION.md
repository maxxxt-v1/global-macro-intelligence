# 實測與部署狀態

程式與手機／桌面介面已建立，GitHub 公開儲存庫與 GitHub Pages 已實際部署。最新遠端 workflow run `#6` 的 `collect-build` 與 `deploy` 均成功，正式頁面回傳 HTTP 200；但該次執行日誌明確顯示 `OPENROUTER_API_KEY` 為空，因此採用無金鑰保守降級，沒有冒充 AI 日更成功。

## 正式部署證據

- Repository：<https://github.com/maxxxt-v1/global-macro-intelligence>
- Workflow run：<https://github.com/maxxxt-v1/global-macro-intelligence/actions/runs/48220922308>
- Commit：`e84d0e59795fda92014563e5f9f18c53bf770f2a`
- `collect-build`：success
- `deploy`：success
- Pages：<https://maxxxt-v1.github.io/global-macro-intelligence/>
- Pages HTTP：200；標題為「觀局 Macro Intelligence｜每日情報報刊」

遠端日誌的關鍵結果是 `Collected 111 bounded fresh candidates from 45 sources`、`AI status: needs_key; chat attempts: 0`、`Rendered mode=live cards=0 html=ok`。所以目前已證明免費架構、採集、靜態生成與 Pages 部署可用，但尚未證明 GitHub Actions 能使用 OpenRouter 金鑰完成 AI 編輯。

## 免費模型實測

2026-12-09 的公開模型目錄沒有找到本系統可用的 Qwen 或 DeepSeek `:free` 變體，所以程式沒有硬套歷史 ID。最小 JSON 推理曾由 `nvidia/nemotron-3-ultra-550b-a55b:free` 成功回傳；Gemma 額外小測收到供應商共享額度 HTTP 429，不當作可用保證。六條 BBC／Reuters 真實標題的小批量測試，NVIDIA 免費模型回傳四張卡；數字比對修正後，四張均通過繁中、ID、引文及數字來源檢查。這是小批量編輯測通，並非完整每日流程已驗收。

原始最小推理結果在 [model-probe.json](model-probe.json)。小批量結果在 [small-editor-test.json](small-editor-test.json)。完整來源及首輪 AI 結果在 [source-and-ai-test.json](source-and-ai-test.json)，修正版完整流程結果在 [latest-live-run.json](latest-live-run.json)。

## 修正版完整流程：本機部分成功

香港時間 2026-12-09 02:56 開始第二輪完整採集，約五分鐘完成。45 個來源全部進入採集檢查；28 個有合時條目，兩個失敗，六個無合時合規條目，九個需要額外金鑰。取得 112 條去重後候選，模型均衡抽樣最多 70 條。

七個批次之中，六個完成編輯；全輪共九次免費 chat 請求。NVIDIA 其中一批沒有合格高分卡，Gemma 31b 備援遭 HTTP 429，免費 router 備援則不符合繁中要求，該批未放行。最後按 Top 2 規則輸出五張卡，分布為體育一張、科技兩張及經濟兩張。真實部分更新保存在 `partial-test-snapshot.json` 及 `site/data/latest.json`；完整持久資料沒有被部分成功冒充成完整成功。

## 來源與驗證

目前配置 47 個來源已全部納入採集；其中 Threads 與 Instagram 是 Google News 公開搜尋樣本，不是平台原生完整熱門榜。上一輪 45 個來源的檢查結果為 28 個正常、兩個失敗、六個陳舊、九個需要額外金鑰；新增社群樣本已另行實測；不是所有來源均可無憑證正常使用。Reddit／YouTube 仍需各自獲准的可選憑證。逐來源 JSON 保留端點、採集時間、最新發布時間、原始／合格條目數和失效原因。

目前本機測通的是「採集→部分免費 AI 編輯→控制鏈查詢→靜態生成」。正常編輯門檻是 7 分；空分類才使用 5–6 分備援。評分、影響與資本動機都是模型判斷，重要事項仍應閱讀原文。DFI 與萬寧均透過官方品牌頁及 DFI 財報母公司引文覆核，控制鏈連至怡和控股；未確認時卡片會如實顯示。

## 尚待完成的唯一遠端設定

`OPENROUTER_API_KEY` 尚未寫入 GitHub Actions Secrets。由於 Secrets API 權限目前回傳 403，不能把金鑰放進程式碼或以不安全方式繞過。請在 GitHub repository 的 **Settings → Secrets and variables → Actions → New repository secret** 建立名稱完全為 `OPENROUTER_API_KEY` 的 Secret，再在 Actions 手動重跑 workflow。完成後應看到 AI chat attempts 大於 0，並重新驗證卡片內容；在此之前不得把目前 0 卡片頁面稱為完整 AI 日更。

本次沒有購買 credits、建立付費訂閱或呼叫付費模型。免費服務額度、地域規則與 GitHub 排程政策可能變更；從雲端測通不等於已從香港本地網絡實測。

## References

[1]: https://openrouter.ai/docs/guides/routing/routers/free-router
[2]: https://support.reddithelp.com/hc/en-us/articles/16160319875092-Reddit-Data-API-Wiki
[3]: https://developers.google.com/youtube/v3/revision_history
[4]: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows
[5]: https://www.jardines.com/our-portfolio/DFI-retail-group
