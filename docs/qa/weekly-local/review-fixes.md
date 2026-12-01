# 首輪問題修正與父代理重驗

日期：2026-12-01。修復批次 `deleg_efeeb0f6`；修復者未部署或推送。

## 修正

1. `matches_base` 要求國家、城市、日期、場館與官網路徑／query 的同展證據；不使用品牌子字串排除新展。場館僅容許明確樓層尾綴差異。
2. 探索 deadline 下傳至 DNS 等待、每個 robots／頁面／跳轉、curl 與子程序；解析、官網驗證及上架前再次檢查。逾時結果不當成成功。
3. 來源本次成功時，同步其歷史場次的來源狀態，但保持歷史 `last_verified_at` 不變；真失敗仍保留並標 error。

新增 `tests/test_discovery_regressions.py`，7 項離線回歸。合成新展只存在測試，不寫入正式資料。

## 實際驗證

父代理於修復交付後重新執行：

- `python -m unittest discover -s tests -p 'test_*.py' -q`：66 tests，OK。
- `npm test`：25 pass，0 fail。
- `python scripts/update_events.py --discover`：9 筆展覽，9 個來源，9 個成功，errors 空。
- `python scripts/update_events.py --validate`：通過。
- `python scripts/build_site.py`：通過。
- 真實 portable Chrome CDP 本機桌機／390px 手機：21 項通過，未捕捉例外與正常載入 HTTP 失敗均為 0。
- 泰國展持續被重新驗證，仍為 2027-09-08～09-10，首次發現時間未重置；ATLife 未重複加入。

時間上限回歸為離線時鐘測試，不以真實等待 240 秒浪費請求。修復代理記錄：原 19 請求／266 秒／3 筆上架，修後 18 請求／240 秒／2 筆上架、第 3 筆候選。

## 狀態

已送獨立複審。此階段僅代表本機重驗成功，尚不代表複審通過、雲端擷取成功或正式站更新。
