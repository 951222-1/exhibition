# B 月份時間軸正式前端：TDD 記錄

範圍：C:/aiii/展覽 的 index.html、assets/app.js、assets/style.css、tests/frontend.test.mjs。未修改 core.mjs、scripts/、data/、.github/、package；未 stage/commit/push、未網路擷取。父代理另負責文件、Chrome、128 後端測試、build、獨立審查與部署。

基準：3f8a36b679a3a0ac2b29e0856a402826f4d7c75d。父代理提供基準 npm 45 / Python 128 / build 已通過；本代理最初 git status 乾淨。

## 實際逐輪 npm test

所有 *.log 保存完整 stdout/stderr；run-tests.py 只摘要輸出到對話，不裁減檔案。

1. 01-group-RED：45 pass / 1 fail，groupTimeline 未存在。
   01-group-GREEN：46 pass / 0 fail。純分組，完整起迄 valid 且 start<=end 才歸起始月；unknown 永遠最後；保持傳入 core 排序與不變性。
2. 02-render-RED：46 pass / 1 fail，renderTimeline 未存在。
   02-render-GREEN：47 pass / 0 fail。safe DOM section、標籤/數量、native button、aria-controls、section tabindex=-1、focus 與 scrollIntoView；空輸入無按鈕。
3. 03-wiring-RED：46 pass / 2 fail，data-id 與正式 rail 接線尚未存在。
   03-wiring-GREEN：48 pass / 0 fail。結果分組與 rail 一起 replaceChildren；loading 先 invalidate data 防 programmatic refresh/reset 回灌 stale results；所有 sort、unknown、跨月、空結果、錯誤、重試、清除保留 region。惡意 id 只用 setAttribute，從不拼任意 selector。
4. 04-cache-RED：47 pass / 1 fail，仍使用舊 token。
   04-cache-GREEN：48 pass / 0 fail。HTML CSS/app、app core import、測試入口統一 timeline-1；未新增 module。
5. 05-compact-B-RED：36 pass / 12 fail，舊 sidebar / CSS / 冗餘日期 tile 不符合核准 B。
   05-compact-B-GREEN：48 pass / 0 fail。上方永遠可見 q/month/topic、closed advanced、唯一 external region 組，移除 sidebar / breakpoint JS 與重複日期 tile；details 離開官網連結窄欄。保留完整日期/國家城市場館/雙連結/警示在 details 外。
6. 06-external-canonical-RED：48 pass / 1 fail。hidden canonical 移出 form 後，bubbles:true 事件不能靠 form ancestry，舊 guard 忽略該事件。
   06-external-canonical-GREEN：49 pass / 0 fail。canonical input/change 直接監聽，不依賴 bubbles；既有 form 事件兼容測試仍保留。
7. 07-final-verification：最終完整 npm test（另存 log）。只強化現有接線測試：明列月內四種排序 ids、native badInput 清空索引，不新增 production 行為。

## 舊期待調整理由（不是弱化核心保障）

- sidebar 230px / filter-disclosure desktop-open mobile-close / sidebar 含篩選標題：已被使用者選定 B 明確取代，改驗上方 filter strip 常駐與僅 advanced 原生收合、無 matchMedia sidebar 接線。
- region 位於原 results toolbar：改驗先於上方 filters；仍唯一 native name=region-choice、taiwan/overseas、defaultTW、逐 input form=filters、disabled、無 tabindex/role 改鍵盤行為；canonical hidden 明確 form=filters。
- 雙欄主題與舊日期大字 rail / 4px row gap：改驗 compact chips、160px 真月份 rail、mobile horizontal overflow 僅在 nav、日期16px完整呈現；沒有縮放/clamp/頁面 overflow-x:hidden。
- 舊 event-list.children 代表文章：現在 children 是 section，將原逐筆斷言改為遞迴 ARTICLE 選取；原計數與每筆 freshness/source failure 斷言值完全保留，不把群組混當文章。
- 配色測試只將舊 event-date token 使用者換為 timeline-heading，保留全部原 cool palette / 無暖色 / focus / 無影子漸層禁令。
- 原 noscript、relative no-store JSON、成功/嘗試/generated 時間、partial/full source、名錄 partial、216h/legacy48 門檻與 malformed payload 測試仍保留。

## 驗證邊界與交接

本代理只跑 npm 單元/DOM-stub/靜態 CSS tests 與 git diff --check。390x844 首筆日期地點、320px 無頁面水平溢位、Enter/Space 真原生鍵盤與 section 捲動位置請父代理用真 Chrome 驗收；不把 stub 結果冒稱瀏覽器像素驗證。

CSS 保留核定冷色 tokens、事實資料16px、操作44px、字串自然換行、非 sticky 索引、section scroll-margin-top:20px；未帶入 prototype 的 A/B 切換、preview banner/API、snapshot、固定資料、frozen date。

執行遇到一次整檔 CSS write 被工具 partial-read guard 拒絕（檔案未變動）；改由 read + targeted patch 完成。git diff --check 曾抓到新增 EOF 空白行，已移除。最後看到 README.md 並行變更，本代理未讀改該文件、未還原父代理工作。
