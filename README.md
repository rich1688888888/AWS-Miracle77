# 奇蹟77｜全臺科技執法地圖

出發前查看路線附近有哪些科技執法點位，也能比較各縣市的設備分布與已公布的測速舉發件數。第九組的 AWS 雲端服務專題，以桌面瀏覽器為主。

[開啟網站](https://miracle77-web.s3.us-east-1.amazonaws.com/index.html) · [直接看地圖](https://miracle77-web.s3.us-east-1.amazonaws.com/map.html) · [8 分 35 秒真人示範](https://youtu.be/c5qT0FB_esI) · [API 規格](assets/final-openapi.json)

## 第一次使用

1. 開啟「科技執法地圖」，選「臺中市」和「科技執法」。免費點位免登入，點圓點查看地點與取締資訊。圖例可展開，底圖的小三角形代表山峰。
2. 到「沿線查詢」輸入「臺中車站」及「臺中公園」，從搜尋結果選取起終點，將範圍設為 300 公尺，再查詢沿線點位。搜尋不到時可在地圖選點。附近道路和反向車道也可能被列入。
3. 在「附近提醒」允許定位，保持網頁在前景。地圖問答可試「臺中市西區有哪些科技執法？」語音輸入需要瀏覽器及麥克風權限。
4. 開啟「統計」比較縣市，切換月份和公布單位。設備數、官方舉發件數是兩種不同統計，未提供資料不代表舉發件數為 0。
5. 正式站會員可從登入視窗使用展示帳號試用 VIP。忘記密碼時，先向管理員取得一次性重設碼。後台僅供獲授權的管理員查看瀏覽與回饋紀錄。

資料為政府公開資料整理的快照，請核對頁面標示的日期。定位結果只供參考，行車以現場標誌為準。地圖使用 [OpenStreetMap](https://www.openstreetmap.org/copyright) 與 Leaflet。

## 在自己電腦執行

安裝 Python 3.12 和 Git。也可在 GitHub 點 Code → Download ZIP，解壓後在專案根目錄開啟終端機，略過前兩行。

~~~sh
git clone https://github.com/rich1688888888/AWS-Miracle77.git
cd AWS-Miracle77
python -m pip install beautifulsoup4
python prepare_deploy.py
python -m http.server 8080 --bind 127.0.0.1 --directory deploy/site
~~~

開啟 [本機地圖](http://127.0.0.1:8080/map.html)，選縣市後確認清單和統計跟著變動。按 Ctrl+C 停止。macOS 或 Linux 可換成 python3。不要直接雙擊 HTML，也不要公開整個專案目錄。

- 本機打包不會部署到 AWS。免費點位讀取 assets/traffic-core.json，不必設定雲端金鑰。地圖底圖、外部函式庫、地址搜尋及路線規劃仍需網路。
- 這份前端保留專題服務網址，部分操作會向外部服務送出請求。請勿在本機版輸入真實帳密或私人地址。會員、AI、回饋及後端測試可能受來源限制或服務狀態影響，完整展示請用正式站。
- 若打包出現 Unexpected files，先把先前的 deploy/site 移到其他位置，再重新打包。

## 專案導覽

| 入口 | 用途 |
| --- | --- |
| index.html、map.html、analytics.html | 首頁、地圖及統計 |
| script.js、traffic-data.js、trip-local.js | 地圖標記、快照及路線距離計算 |
| admin.html、feedback.html、auth.js | 管理、滿意度及會員介面 |
| [資料處理流程](DATA_WORKFLOW.md)、monthly_update.py | 公開來源整理、更新與驗證 |
| [AWS SAM 範本](infra/template.yaml)、infra/runtime | API Gateway、Lambda 與後端處理 |
| supabase/schema.sql、recovery.sql、functions | 會員、權限、密碼重設與 Edge Function |
| architecture.html、poc.html、budget.html、log.html | 架構、跨組測試、成本及專題紀錄 |
| mobile/ | 早期行動版實驗，桌面展示不需要 |

![系統架構圖](assets/cloud-architecture.svg)

## 開發驗證

使用 Node.js 22 及 Python 3.12，在根目錄執行下列指令。這組檢查不需要真實會員或 AWS 部署權限。

~~~sh
python -m pip install beautifulsoup4 boto3 pyyaml
python verify_site_info.py
node test_static_map.js
node test_trip_local.js
python -m unittest discover -s infra -p test_final_project.py
~~~

要重現後端測試，可在正式站 PoC 頁呼叫 GET /status 和 GET /sources，查看狀態碼、資料版本與來源時間。POST /updates 需要 AWS IAM 授權。

## 自行部署前

1. 只將 deploy/site 的內容發布到自己的靜態網站。先替換 assets 下的服務設定、trip-config.js 以及程式中的專題網址，確認 CORS 允許自己的 HTTPS 網域。
2. 檢視 infra/template.yaml 的參數及現有角色需求。部署程式含專題專用資源名稱，執行前請先修改並檢查費用及寫入目標。不要直接批次執行所有 Python 檔。
3. 使用自己的 Supabase 專案，依序套用 supabase/schema.sql、supabase/recovery.sql。設定函式來源白名單與伺服端 ADMIN_IDS（逗號分隔）。資料庫維護工具讀取 DATABASE_URL。服務角色金鑰只能放在後端。
4. auth.js 的重設請求使用獨立的 miracle77-recovery 端點。自行架設時需另行部署該端點，或將請求對應至主函式的 reset-password 路由。此程式庫不含正式站帳戶、私密金鑰、私人日誌、會議照片及完整雲端環境。

5. examples/ 保留 GitHub Actions 工作流程範例，預設不執行。啟用前請檢查排程、IAM 權限及儲存桶名稱。舊班級建帳程式依賴私有名單，僅供參考，請勿沿用學號作為正式密碼。

影片與網站若有差異，請以當前頁面的資料版本為準。
