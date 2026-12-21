# 資料整理與學生 AWS 部署

## 每月更新（部署入口）

`python deploy_monthly_update.py` 使用當次程序的 AWS 臨時憑證，先部署並實際試跑 `Miracle77MonthlyUpdate`，成功後才啟用 EventBridge 每月 1 日臺灣時間 10:00 的排程。部署結果以 `audit/monthly_update_dry_run.json`、`audit/monthly_update_apply.json` 和 AWS 排程狀態為準。

更新器從已登錄的 9 份官方 CSV 來源頁查找新附件，核對欄位、筆數與座標，合併新增／修改紀錄，再逐筆讀回 DynamoDB、核對 S3 快照，最後切換版本。下載失敗、欄位改變或來源筆數減少超過 20% 時保留該來源原資料，其餘成功來源可個別更新；警政署全國來源失敗時停止發布。各來源結果寫入 S3 `update-status/latest.json`，可看出未更新成功的來源。已接受的來源雜湊另存，來源未變動時不重複發布。

範圍包括警政署全國測速名冊與已登錄的市縣官方座標 CSV；不代表全臺每一份 PDF、新聞公告都已可自動解析。PDF、未定位路段、建置計畫及來源刪除需人工核對，既有資料不因官方來源暫時漏列而直接刪除。Learner Lab 的服務限制與停用狀態仍可能影響排程執行。

整個 Lab 的支出目標為約 20 美元。每月一次、Lambda 512 MB／最長 900 秒、日誌保留 7 天；實際支出須查看 Lab 帳務，並非金額達標或硬性停費保證。

## 行程助手與歷史分析

`deploy_website_upgrade.py` 建立 `Miracle77TripApi`、Glue 資料庫 `miracle77_history` 與 Athena 工作群組 `Miracle77History`，從真實 S3 快照彙整縣市統計。每次 Athena 查詢掃描上限 20 MB，結果快取 10 分鐘；每月更新器會延續快照統計。歷史收錄數增減包含資料校正，不能解讀為現場設備增減。

本 Lab 於 2026-10-28 實測拒絕 `geo:CreateRouteCalculator`、`geo:CreateGeofenceCollection` 與 `cloudfront:CreateDistribution`，詳見 `audit/upgrade_services.json`。網站使用 S3 HTTPS；未配置 CloudFront。路線由 OSRM 公開示範服務提供（非商業課堂展示、全球每秒最多一次、全站每日最多 40 次），國土測繪中心提供地點搜尋。附近提醒使用 AWS Lambda 計算距離，並非 Amazon Location 地理圍欄事件；使用者必須同意傳送定位，頁面離開前景時停止。

`publish_upgrade_assets.py` 僅發布明確列入網站套件的資產，並驗證公開檔案與資料版本。API URL 位於 `assets/site-config.json`，不包含憑證。臨時 AWS 憑證只放在執行程序環境中。測試入口：`python -m unittest test_trip_api test_monthly_update test_coordinate_verification test_data_pipeline` 與 `node test_map_data.js`。

原始資料與程式備份在 `audit/baseline-20261016/`。新的作業入口如下；舊的單縣市上傳程式現在只做本機預覽，避免漏傳驗證欄位。

## 本機資料整理

1. `python fetch_official_sources.py`：下載有來源頁、URL、雜湊紀錄的官方 CSV。已下載且雜湊一致的檔案不會重複下載。
2. `python rebuild_datasets.py`：從備份與已下載來源重建資料。新北使用 2026-10-15 公告附的三份清單，CSV 對照來源位於 `probe_downloads/refresh_20261016/`。不會把查不到的位置猜成行政區中心。
3. `python refresh_pending_geocodes.py`：只補查仍缺的門牌／路口；已精確匹配的不重查。道路里程、區間、移動式與待啟用公告另行列管。
4. 再執行重建，將新快取結果套用。查看 `audit/rebuild_summary.json` 與 `audit/pending_locations.csv`。
5. `python -m unittest test_coordinate_verification test_data_pipeline -v` 驗證座標誤判、資料完整性和上傳／API 行為。
6. `python dataset_upload.py all` 只做本機驗證與資料版本計算，不要求憑證、不連線 AWS。
7. `python prepare_deploy.py` 建立 `deploy/site/`、`deploy/lambda.zip` 與檔案雜湊清單。

若要重跑本機地圖資料測試，先由 `dataset_upload.prepare_records()` 產生 `audit/local_preview_data.json`，再執行 `node test_map_data.js`。這是測試用檔，不會隨網站部署。

## 資料規則

- `data_source` 是設備名冊來源；`coordinate_source` 是座標來源。補充來源保留在 `additional_sources`。
- `verified` 只表示該筆通過本專案的座標規則，不表示所有執法清單都已完整收錄，亦非現場設備狀態保證。
- 門牌本號、附號、巷弄與路段須精確匹配，不接受「2號」包含在「82號」的判斷。
- `equipment_mode=mobile` 是可移動執法公告，不能當常駐設備。
- `operational_status=planned/announcement_only` 不顯示成已啟用設備。連江目前收錄的是 2026-09-09 官方消息中的四處建置計畫，沒有猜測座標。
- 多點公告的座標按原表另列官方點位，群組列 `record_role=group` 只保留來源，不重複繪圖。端點連線不等同道路形狀。
- 未取得精確座標的資料保留 review/pending 並列出原因；不為提高成功率而放寬驗證。
- 警政署全國檔的國道路線以「國道及其他道路」另列，不冒充縣市。新北的收錄範圍以最新市府名冊為準，警政署資料僅用於比對補座標。

## 需要 Learner Lab 的階段

全站資訊與每週紀錄：共用資料維護於 `assets/site-info.json`。`prepare_deploy.py` 會先執行 `sync_site_info.py`，同步七頁的資訊日期、POC／工作紀錄第六週內容、POC 驗證與限制、預算週誌及架構／預算服務表，並更新 SVG 日期。修改功能時須一併更新共用資料中的完成項目、限制與驗證依據，並檢查個別頁面的介紹及架構圖；這是發布同步流程，不會自行推測新功能或編造歷史帳單。`python verify_site_info.py` 檢查七頁、連結錨點、SVG、發布同步是否冪等，以及舊版敘述是否殘留。每月來源狀態與縣市完整度仍以執行期 JSON 為準。

2026-10-29：起終點加入 Photon／OpenStreetMap 店家與地標搜尋，和國土測繪中心地址查詢並行。只在使用者按下搜尋或 Enter 時呼叫，非逐字自動完成；每日沿用 120 次地點查詢限制，外部店家請求以 DynamoDB 全站鎖保持至少 1.1 秒間隔，查詢結果快取 24 小時。`place_search.py` 使用可辨識的 User-Agent、臺灣範圍及國碼檢查，前端顯示來源與完整可取得的分店地址；來源失敗時保留其他來源結果並顯示警告。`place_admin_names.json` 由已收錄的縣市／行政區名稱產生，用來將「神岡麥當勞」分詞，沒有硬編特定分店座標。Photon 公共服務適用少量專題展示，沒有可用性保證；規則見 https://github.com/komoot/photon#demo-server 。搜尋來源可由 Lambda 的 `PHOTON_SEARCH_URL` 調整。

2026-10-28：`ticket_stats.py` 每月讀取警政署資料集 13908 最新年度資源，依「月份／單位／設置位置」保留最後公布日的當月累計值，不把累計欄位重複相加。`assets/ticket-stats.json` 與 `assets/coverage-status.json` 是會隨每月更新變動的執行期資料；網站發布會保留較新的雲端版本。統計日期不等於完整月份，缺少資料不是零件。

PDF 監控目前明確登錄新北三份、花蓮一份公告（`assets/pdf-sources.json`），比對核對過的 SHA-256。變更後自動保存原檔並擷取文字至 `source-review/pdf/`；掃描圖片或無法驗證的資料仍留待核對，不直接產生座標。這不是全台公告完整監控。部署依賴請先執行 `python -m pip install pypdf==6.21.3 --target deploy/pdf-deps`，套件包含授權檔。

Android 測試 APK 與 iPhone 程式在 `mobile/`，詳見 `mobile/README.md`。背景定位尚未實機驗證；正式會員與金流依使用者指示暫緩。Lab 兩個允許區域都無法讀取嘉義縣及屏東指定來源，第二區域測試函式已移除；保留檢核報告，不假裝連線已修復。

本機作業不需要開 Lab。正式上傳前再啟動 Lab，取得有效的三項暫時憑證。不要把憑證貼進 CSV、程式、工作日誌或 Git。上傳程式可讀既有環境變數，或使用不顯示內容的終端輸入。

1. 先檢查學生 AWS 帳戶、區域 `us-east-1`、`TrafficEnforcement` 資料表與 Lambda `GetTrafficData`。
2. 查現有 Lambda handler 後，部署 `deploy/lambda.zip`（內容為 `lambda_function.py`，對應 handler `lambda_function.lambda_handler`）；核對 Function URL 的 CORS 設定與 LabRole 的 `GetItem`/`Scan` 權限。
3. 執行 `python dataset_upload.py all --apply`。先讀雲端現況，輸出差異摘要，再寫完整資料。每個版本使用獨立儲存鍵，避免未完成上傳影響上一版。
4. 程式會一致性讀回每筆資料，再將 API 版本快照存至 S3 `data-snapshots/` 並核對 SHA-256，全部相同才更新 `__dataset_current__` 標記。Lambda 讀取小型版本標記與 S3 快照，避免每次開地圖掃描整張資料表；支援 gzip 壓縮，舊資料保留。LabRole 需有既有儲存桶的 `s3:GetObject` 權限，上傳憑證另需 `s3:PutObject`。
5. 成功結果保存於 `audit/cloud_sync_result.json`。查核 API 筆數、縣市、驗證狀態與本機版本一致。
6. 執行網站上傳 BAT，或將 `deploy/site/` 同步到 `miracle77-web`。只會上傳指定網站資產，不包含原始公告、CSV、備份、快取和稽核檔。
7. 實際開網站驗證免費／VIP、縣市篩選、待啟用資料與座標顯示。

已具環境變數憑證時，也可使用 `python -u deploy_cloud.py` 完成資料發布、九個網站資產上傳及 SHA-256 讀回比對。此入口先核對既有學生帳戶，不刪除 S3 其他檔案；Lambda 套件須先依第 2 步部署。雲端部署前的備份保存在本機 `audit/cloud_baseline/`，不納入 Git。

`python verify_cloud.py` 會從公開 API 讀取 gzip 回應、與本機完整快照逐筆比對，再核對九個公開網站檔案雜湊，輸出 `audit/cloud_verification.json`。網站同步不使用 `--delete`，以保留資料版本快照與原有物件。

盤點時 API 的 `dynamodb:Scan` 遭組織服務控制政策明確拒絕。若 Lab 啟動後仍相同，須由課程環境恢復允許的權限；更改 Python 程式不能解除該拒絕。此時保留本機產物，不宣稱雲端部署成功。
# 帳務摘要

`billing_update.py` 以目前 Lab 帳戶篩選 Cost Explorer 的 UnblendedCost，按月份、服務與費用類型保存至 `assets/billing-status.json`。公開摘要不包含帳戶識別或原始錯誤；失敗保留上次成功值並標為過期，沒有資料不視為零。預算頁只讀 S3，避免每次瀏覽產生 Cost Explorer 費用。每日排程是否實際啟用以 `audit/billing_deploy.json` 為準；帳務更新仍依賴 Lab 資源與授權可用。資料範圍為帳戶，不是網站專屬成本或課程額度餘額。

# 健康檢查與私人備份

`operations.py` 由兩條 EventBridge 排程觸發：每 15 分鐘檢查，以及每天臺灣時間 10:30 備份。檢查包括公開地圖頁、點位 API 與目前發布快照雜湊、行程 API OPTIONS 連線、備份 36 小時新鮮度及每月更新 40 天新鮮度；不呼叫外部搜尋或路線供應商。連續兩個 15 分鐘指標異常或缺少回報，CloudWatch 標準警報透過 SNS 通知已確認訂閱的信箱，恢復時也通知。Lab 停用可能造成缺少回報，不能把檢查通過解讀為完整路線功能或全台資料皆正確。

私人儲存桶 `miracle77-backups-649604032241` 開啟所有 S3 Block Public Access，預設 SSE-S3 加密。`daily/YYYY-MM-DD.zip` 保存已核准公開檔案、目前點位快照與 DynamoDB 發布標記，逐檔 SHA-256 校驗及讀回驗證，保留 30 天；不包含完整 DynamoDB 表、快取、原始 CSV 或 Lambda 原始碼。隔離還原測試寫在 `restore-check/` 下，保留 7 天，正式網站不被覆蓋。

復原前先執行 `python restore_backup.py daily/YYYY-MM-DD.zip` 驗證內容。加上 `--apply` 才會覆蓋正式 S3 檔案，逐檔讀回後最後恢復發布標記；此操作應在需要復原時明確決定。正式復原後須重新核對 API、目前版本與網站。最新部署證據為 `audit/operations_deploy.json`，對外僅公開 `assets/health-status.json` 與 `assets/backup-status.json`，不包含信箱與備份桶識別。部署網站時保留這些檔案的較新雲端紀錄，避免舊本機摘要覆蓋排程結果。

# 班級帳號與 VIP

`deploy_membership.py` 從私人的 `audit/private/class_ids.json` 建立 54 位同學及教師展示帳號。固定四位組員 VIP，其餘 50 位使用系統亂數抽選 25 位；結果只存於 `audit/private/account_roles.json`，後續部署不重新抽樣或重設已修改的密碼。原始 Excel 不修改，成績及姓名不匯入帳號表，也不發布學生名單。

私人 DynamoDB `Miracle77Accounts` 與公開點位資料表分開。學生帳號與初始密碼同學號；教師公開展示帳密為 `jdwang`，VIP 但沒有管理功能，禁止修改公開展示密碼。密碼使用獨立亂數 salt、PBKDF2-HMAC-SHA256 600000 次；工作階段使用 256 位元隨機 token，資料庫只存摘要，伺服器強制 8 小時到期，登出撤銷。改密碼增加版本號，使所有舊工作階段失效；新密碼至少 10 字且不可同學號。登入有全站、IP 摘要及失敗次數限制，日誌不記錄請求本文、密碼或 token。

地圖從 `Miracle77Membership/points` 取得帳號允許的結果，Trip API 對 `include_speed=true` 驗證工作階段及即時 VIP 紀錄。一般會員或訪客不能以修改前端開關解鎖這些會員端點；原本用於統計、公開來源與校驗的完整官方資料 API／S3 快照仍公開，教師 VIP 帳密也公開，因此這是課堂功能資格示範，不是付費資料保密機制。

公開 `assets/auth-config.json` 只有 API URL；私人名單、密碼雜湊及工作階段不進網站或網站 ZIP 備份。部署會更新備份檔案清單 `assets/backup-files.json`，讓之後每日備份包含新的登入頁資產，並將會員 API 與帳號表可讀性加入健康檢查。帳號表不是這份網站 ZIP 的還原範圍。部署與權限實測摘要為 `audit/membership_deploy.json`。

# 管理後台、瀏覽同意與滿意度

`admin.html` 的私人 API 只允許 `auth_common.ADMIN_USERS` 中四位學生，且 DynamoDB 帳號必須有 `admin=true`。依使用者要求，四個帳號登入後直接查看，不需啟用碼或先改密碼。教師公開展示及其他帳號沒有管理資格。舊啟用碼已停用；部署不重設任何人的密碼。

`insights.js` 在訪客選擇允許後才送出本站頁面名稱及時間；登入時關聯帳號，訪客不記錄身份。不同意仍可使用網站，可從頁尾變更選擇。沒有站外歷史、搜尋字詞、密碼、完整網址參數或定位。這是由前端回報的頁面紀錄，可能遺漏或重複，不是獨立訪客統計，不能補回啟用前的瀏覽。

`feedback.html` 提供登入會員的 1–5 分滿意度、功能類別及最多 1000 字意見，每帳號每日最多三份。預設不在後台顯示帳號，該回覆列不保存帳號；登入仍用於私人限額。文字意見只以 textContent 呈現，不執行 HTML。

活動及回覆保存於私人 `Miracle77Insights`（pk=種類#臺灣日期，sk=UTC時間#UUID），TTL 30 天。後台按日期 Query、每批 50 筆，另依 expires_at 排除過期但尚未由 TTL 清除的紀錄。平均值明確只涵蓋已載入的回覆。這個私人資料表不放進公開網站 ZIP 備份，也沒有公開資料匯出。實際部署以 `audit/admin_deploy.json` 為證據；部署測試的合成瀏覽／回覆會依獨立 UUID 刪除，不當成真實使用者回饋。

