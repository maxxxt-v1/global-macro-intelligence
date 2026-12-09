# 觀局 · 全球大局情報

這是一套手機與電腦都能閱讀的獨立靜態 Dashboard。Python 每日採集新聞與社群趨勢，用當日可用的 OpenRouter 免費模型編輯，再由 GitHub Actions 發佈到 GitHub Pages。不需 Excel、資料庫、常駐伺服器或 Manus 付費訂閱。

目前正式部署尚未完成。預定儲存庫為 `maxxxt-v1/global-macro-intelligence`；GitHub 建立儲存庫曾回傳 403，尚未完成登入與授權。修正版完整採集已有五張真實新聞卡，但七個 AI 批次只有六個成功，仍標示部分更新，完整 AI 日更尚未驗收。

**免費不等於永久或準時保證。** GitHub 與 OpenRouter 的免費政策可能改變；排程可能延遲。AI 或來源故障時會顯示降級狀態，保留最後成功資料，不會默默改用付費模型。[1] [2]

## 6 步啟用

1. 用自己的免費 GitHub 帳號開啟 [建立儲存庫](https://github.com/new)。名稱可填 `global-macro-intelligence`，選 **Public**，按 Create repository。免費 GitHub Pages 需要公開儲存庫；不要把金鑰放進程式碼。[3]
2. 在電腦解壓本專案，上載所有檔案與資料夾，包括隱藏的 `.github/workflows/daily.yml`。GitHub 頁面選 Add file → Upload files，拖入檔案後 Commit changes。macOS Finder 按 `Command + Shift + .` 可顯示隱藏檔案；不要只上載 ZIP，GitHub 不會自動解壓它。
3. 在 [OpenRouter Keys](https://openrouter.ai/settings/keys) 建立 API Key，不需設定付費模型。回 GitHub 儲存庫：Settings → Secrets and variables → Actions → New repository secret。Name 填 `OPENROUTER_API_KEY`，Secret 貼金鑰，再 Add secret。金鑰只存這裏，不放 README、網頁或 `.env` 提交。
4. 在 Settings → Pages → Build and deployment，把 Source 設成 **GitHub Actions**。不要選 Deploy from a branch，本專案會自行上載靜態網站。[4]
5. 在 Settings → Actions → General → Workflow permissions，選 **Read and write permissions** 並 Save。若帳號或組織禁止 Actions 寫入，資料快照保存會失敗，需要先解除相應限制。
6. 在 Actions 選「每日觀局情報與 Pages 部署」→ Run workflow → Run workflow。等 `collect-build` 與 `deploy` 都變綠色，再開 Settings → Pages 提供的網址：`https://你的帳號.github.io/global-macro-intelligence/`。之後每天香港時間 08:00 排程執行一次；不是保證在 08:00 已完成。[2]

若主要使用 iPhone，Safari 可建立儲存庫和設定 Secrets／Pages；大量程式檔案上載建議用電腦，避免漏掉 `.github` 隱藏資料夾。日常閱讀不需電腦。

已安裝並登入 GitHub CLI 的電腦可執行 `python scripts/deploy_github.py --repo 你的帳號/global-macro-intelligence`。工具會保留原專案 remote，以獨立副本上載，安全寫入環境變數中的金鑰並啟用 Pages。若要由工具建立公開儲存庫，另加 `--create --public`；帳號需有建立、程式寫入、Actions Secrets 與 Pages 管理權限。權限不足時會停止，不會宣稱部署成功。

## 哪些資料可直接免費取得

目前設定有 45 個配置來源。BBC、Reuters 經 Google News RSS、Nature Medicine、香港政府、香港金融管理局等是權威候選。Google Trends 多地區 RSS 和 Hacker News 官方 Firebase 可免金鑰取得。Trends 顯示的是各地區熱詞樣本，不是全球加權總榜。[5] [6]

Reddit 的未認證 JSON／RSS 可能被封鎖，因此本系統會標示失敗或需要認證。可選填已獲准的 `REDDIT_ACCESS_TOKEN` Secret；短效 token 過期後需更新，本版本不承諾無憑證 Reddit 永久穩定。YouTube 可選填免費 Google Data API 的 `YOUTUBE_API_KEY`，並把 key 限制為 YouTube Data API v3。現行 `mostPopular` 已不是舊全站 Trending，來源範圍按 Music／Movies／Gaming 與地區標示。沒有這兩個額外金鑰，其他來源仍會運作。[7] [8]

## 頁面怎樣選新聞

來源候選最多 140 條。模型均衡抽樣最多 70 條，每批 10 條，整輪最多 12 次 chat，最多使用 3 個模型。「文、體、藝、醫、科、經、Fashion」各領域最多兩條，正常門檻為全球重要性至少 7／10；若某分類沒有 7 分以上卡片，才補入最高的 5–6 分備援，避免分類空白。模型把片段改寫為繁體中文，剔除八卦、日常賽果、早期動物實驗、普通開幕與每日股市小波動。每條卡片保留原文連結、地區、發布時間與「官方權威媒體」或「社交媒體熱話」。

逐卡驗證會保留合格的高分卡，剔除不合格卡並寫入診斷。中英文數值會正規化，例如 `6 million` 會轉為 `600萬`。商業相關卡片會顯示「背後勢力／母公司」及「微動作資本意圖」。控制鏈有來源及資料日期；未知時明說未確認。資本意圖標為分析推論，不把模型猜測當作公司披露。模型只讀標題與 RSS 片段，重要個案仍應開啟原文。

## 免費模型如何備援

每輪重新讀 OpenRouter 模型目錄，只選 ID 為 `:free` 或 `openrouter/free` 且全部價格欄位為零的模型。provider 的 `max_price` 也設為 0。最多選三個，優先採用當日真實存在的 Qwen／DeepSeek 免費變體；如果這兩系列當日沒有免費版本，改選其他零價格模型，最後可用免費 router。設定模型偏好也不能放行付費模型。

每輪 AI 請求最多 12 次。AI POST 連線逾時為 5 秒，讀取逾時為 150 秒，整體 deadline 為 180 秒。OpenRouter 未購買足額 credits 的帳號現行免費日限額是 50 次，另外有每分鐘限制；測試或手動重跑會共用當日額度。[1] 若遇 429、空白或壞 JSON、地域限制或模型下架，依次使用免費備援，仍失敗便保留舊卡片。從 GitHub runner 測通不等於香港本地網絡已測通；手機只讀 Pages，不會呼叫 AI。

## 本機執行與實測

需 Python 3.12。系統沒有 npm 套件依賴；`package.json` 只提供方便命令。

```bash
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell 改用：.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q

# 用終端的安全輸入讀取金鑰，不顯示內容、不寫進檔案：
# macOS / Linux bash
read -rsp 'OpenRouter API Key: ' OPENROUTER_API_KEY; echo
export OPENROUTER_API_KEY

# 檢查所有設定來源與免費模型目錄（不做 AI 推理）
python -m pipeline.run --probe
# 真正做最小免費推理測試（最多三個候選，成功便停止）
python -m pipeline.run --probe-models
# 每日正式流程
python -m pipeline.run
cp fixtures/demo.json site/demo.json
cp README.md site/README.md
python -m http.server 3000 --directory site
```

Windows PowerShell 可用 `$s = Read-Host 'OpenRouter API Key' -AsSecureString`，再以 `[System.Net.NetworkCredential]::new('', $s).Password` 設定 `$env:OPENROUTER_API_KEY`；不要把真實金鑰寫進命令歷史。

公司官方 PDF 證據重查需要 Poppler 的 `pdftotext`。GitHub Actions 已自動安裝；本機 Linux 可安裝 `poppler-utils`，macOS 可用 `brew install poppler`。缺少工具時只影響 PDF 證據覆核，控制方會標記待覆核。

`--no-ai` 只檢查來源並保留舊卡。`--demo` 只生成假設情境示例，不寫入 `data/` 持久資料；不可把它當即時新聞發佈。來源診斷在 `reports/source-probe.json`，模型推理診斷在 `reports/model-probe.json`。每日完整執行會正常寫入 `reports/live-run.json`；GitHub Actions 會把診斷上載為 artifact。`scripts/diagnose_editor.py` 可使用儲存的最多 6 條真實候選，只做 1 次免費請求以診斷編輯器。這些檔案不含金鑰。

## 最常見問題

頁面沒有新聞：看 AI 狀態及來源狀態。首次沒有金鑰或合格輸出時會顯示空狀態，這是寧缺勿濫。閱讀示例有醒目的假設標記，不會冒充今日情報。

資料很舊：頁面顯示最後完整成功時間和本次檢查時間。先看 Actions 最新 run，再看來源是否陳舊或免費模型是否限流；重新執行也會耗免費請求額度。AI 或來源故障時保留上次完整快照。部分成功只更新 `site`，不覆寫完整 `data` 快照。

部署失敗：確認儲存庫是 Public、Pages Source 是 GitHub Actions、Workflow permissions 可讀寫，且 `.github/workflows/daily.yml` 已上載到 `main`。若快照 commit 被 branch protection 擋住，需要允許該機械人寫入或調整你的保護規則。

長期沒更新：公開儲存庫長期無活動時，GitHub 可停用 schedule；到 Actions 重新啟用，並定期確認排程狀態。不能用這套免費服務保證無限期零維護。[2]

## 架構、來源及驗證

完整檔案結構與故障處理在 [架構文件](docs/ARCHITECTURE.md)。部署驗證及資料源實測見 [實測與部署狀態](docs/VERIFICATION.md)。編輯規則在 `pipeline/editor.py`，來源清單在 `config/sources.json`，控制鏈種子在 `config/ownership.json`。

## References

[1]: https://openrouter.ai/docs/api_reference/limits "OpenRouter credit limits and rate limits"
[2]: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows "GitHub scheduled workflow events"
[3]: https://docs.github.com/articles/creating-project-pages-manually "GitHub Pages availability"
[4]: https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages "GitHub Pages custom workflows"
[5]: https://support.google.com/trends/answer/3076011?hl=en "Google Trends Trending now"
[6]: https://github.com/HackerNews/API "Official Hacker News API"
[7]: https://support.reddithelp.com/hc/en-us/articles/16160319875092-Reddit-Data-API-Wiki "Reddit Data API Wiki"
[8]: https://developers.google.com/youtube/v3/revision_history "YouTube Data API revision history"
