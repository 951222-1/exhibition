# 照護展覽誌

只整理**展覽資訊**的繁體中文網站，涵蓋臺灣與海外的輔具、長照、遠距醫療、智慧醫療。第一版採官方來源白名單自動更新，不是新聞聚合器或全網搜尋服務。

- 網站預定網址：<https://951222-1.github.io/exhibition/>
- 原始碼：<https://github.com/951222-1/exhibition>
- 本機資料夾：`C:\aiii\展覽`

## 功能

- 搜尋展名、原文名稱、城市、場館、主辦單位、介紹。
- 主題複選（符合任一所選主題），搭配臺灣／海外、國家、城市、月份、日期範圍、展期狀態與排序。
- 採展覽所在地日期、包含結束日；篩選以展期重疊判斷，跨月展覽不漏收。
- 預設只顯示未結束展覽；可切換歷史或全部。
- 官方來源、最後成功查核、部分／全部來源成功時間、過期與擷取失敗提示。
- 手機響應式、鍵盤焦點、表單標籤、載入失敗重試、空結果、無 JavaScript 提示。

## 自動更新

`.github/workflows/site.yml` 由 `main` 的網站／程式變更、手動執行或排程觸發：

1. 執行前後端單元測試。
2. 查核官方 `robots.txt`，再取得官方展覽頁。
3. 限定展期區塊解析明確年月日、確認展覽識別與場館。
4. 更新並提交 `data/events.json`。
5. 建立最小 `_site` 發布目錄，直接部署 GitHub Pages。

排程 UTC **00:17、12:17**，即臺灣時間 **08:17、20:17**。不需本機持續開機。GitHub 排程可能延遲或停用，並非準點 SLA；網站以成功查核時間判斷是否過期，不以產檔時間冒充成功。

資料提交與部署在同次工作流程完成，不依賴 `GITHUB_TOKEN` 推送再觸發另一流程。Actions 固定 commit SHA；不需要付費 AI／搜尋 API 或私人 token。

### 失敗處理

- 網路、TLS、逾時、robots、日期歧義或未知場館：保留該來源上次有效資料，標示本次失敗，不改成功時間。
- 首次失敗的來源不編造展覽。部分成功則更新成功部分；全部失敗仍先發布保留資料與警示，再將工作流程標為失敗。
- 超過 **48 小時**無成功查核顯示資料可能過期。
- 資料先驗證，再以原子取代方式寫入，避免壞檔覆蓋有效資料。
- 保留歷史屆次；新屆只採官方明示年份，絕不將去年日期加一年。

## 首批官方來源

| 來源 | 地區 | 分類 | 官方頁 |
|---|---|---|---|
| ATLife | 臺灣／臺北 | 輔具、長照、智慧醫療 | <https://www.chanchao.com.tw/ATlife/visitor.asp> |
| 台灣醫療科技展 | 臺灣／臺北 | 智慧醫療 | <https://expo.taiwan-healthcare.org/zh/> |
| HATS 高齡健康產業博覽會 | 臺灣／臺北 | 長照、智慧醫療 | <https://www.taiwan-healthcare.org/hats/zh/exhibit.php> |
| REHACARE | 德國／杜塞道夫 | 輔具、長照 | <https://www.rehacare.com/en/At_a_glance> |
| DMEA | 德國／慕尼黑 | 遠距醫療、智慧醫療 | <https://dmea.de/en/facts/> |
| MEDICA | 德國／杜塞道夫 | 遠距醫療、智慧醫療 | <https://www.medica-tradefair.com/en/Exhibit/Information/At_a_glance> |
| MEDICAL JAPAN 東京 | 日本／東京 | 長照、智慧醫療 | <https://www.medical-jpn.jp/tokyo/ja-jp/about.html> |
| MEDICAL JAPAN 大阪 | 日本／大阪 | 長照、智慧醫療 | <https://www.medical-jpn.jp/osaka/ja-jp/about.html> |

同場構成子展合併，東京／大阪因不同地點與展期分開。分類根據見 `data/sources.json` 的 `classification_note`；不是看到 digital 就標遠距醫療。主辦單位無足夠查核依據時留空，不憑印象補值。

查核注意事項：
- DMEA 2027 在慕尼黑，不沿用柏林。
- 台灣醫療科技展最後一天另列一行，須讀完整展期。
- HATS 舊 title／JSON-LD 與新正文不一致，取新年度招商正文。
- ATLife 使用標準 `curl` 處理憑證相容性，保留預設 CA／主機名驗證，不使用 `-k`、不關閉驗證。
- Medical Taiwan 通用 robots 禁止；CMEF robots 回傳 HTML 錯誤頁；WHX 直接擷取受阻，第一版未納入。不能冒用搜尋引擎 UA 或用第三方摘要補值。

## 本機使用

需求：Python 3.12+、Node.js 22+、`curl`；無第三方執行相依套件。

```bash
# 離線單元測試
python -m unittest discover -s tests -p 'test_*.py' -v
npm test

# 真實擷取與更新（會發出網路請求、寫入資料）
python scripts/update_events.py

# 僅驗證，不發出網路請求
python scripts/update_events.py --validate

# 僅檢查既有健康度；全部來源失敗時回傳非零
python scripts/update_events.py --health

# 建置、預覽與部署相同的成品
python scripts/build_site.py
python -m http.server 5188 --bind 127.0.0.1 --directory _site
```

開啟 `http://127.0.0.1:5188/`，不要直接雙擊 HTML，避免 `file://` 的模組／JSON 限制。`_site` 為產生目錄；若裡面有非本程式產生的檔案，建置拒絕刪除。

## 維護邊界

**日常不用逐筆輸入展期，不代表永久零維護或全球零漏收。** 本版追蹤核定來源；新增主辦單位、官網改版、場館改名或永久阻擋時，仍需調整 adapter 與測試。固定中文名稱、簡介與分類是查核過的來源設定；展期與查核狀態由程式更新，不宣稱會自動翻譯全文。

新增來源前，確認官方身分、展期頁、robots、穩定日期 anchor、明示年份、場館與分類證據。`tests/fixtures/official-windows.json` 只保存供離線回歸測試的官方原文短片段，不是網站正式資料來源。

網站不提供醫療建議、不收會員資料、無追蹤分析。票價、報名、開放時間及變更仍以官方網站為準。

## 檔案

- `index.html`、`assets/`：繁中介面、篩選、資料健康度。
- `data/sources.json`：官方來源 adapter 與分類依據。
- `data/events.json`：真實擷取資料、時間與來源狀態。
- `scripts/`：更新、驗證、最小靜態建置。
- `tests/`：前後端回歸測試、官方日期短片段。
- `docs/qa/`：實際桌機／手機瀏覽器測試與畫面。
