# 原生背景提醒測試

網站本身仍只有前景定位。以下原生程式以手機本機計算取代每次定位呼叫 Lambda；沒有保存或上傳使用者座標。只下載公開的免費核心點位，會員及付款依使用者指示暫緩。

## Android

`android/build.ps1` 使用本機 Android SDK 34 與 Android Studio JDK，沒有額外套件。執行後產生 `android/build/miracle77-reminder-test.apk`，使用專案內測試簽署金鑰，非正式商店簽署。最低 Android 8。

由 App 畫面按「開始」，核准精確定位及通知後啟動 location foreground service。持續通知提供停止按鈕；鎖屏或切換 App 不主動停止。服務不在開機或被終止後自動重啟；最多四小時。移除工作與按停止會清除定位監聽。

## iPhone

`ios/` 包含 SwiftUI、CoreLocation、通知與背景 location 設定。在有 Xcode 的 Mac 執行 `xcodegen generate`（使用 `project.yml`），開啟產生的 Xcode 專案，選擇自己的 Signing Team，編譯到 iPhone。此 Windows 尚未編譯或簽署 iOS，沒有 IPA 或 TestFlight 發布。

## 提醒規則與驗收

- 只使用已驗證 Point，排除尚未啟用、宣導資料、群組及純測速 VIP 圖資。
- 定位新鮮度 15 秒內、精度 30 公尺內、速度 >= 2.5 m/s、有有效行進方位。
- 前方 250 公尺、方位差 <= 45 度、側向偏移 <= 25 公尺、官方「由南往北」等明確行進方向差 <= 60 度才發聲；方向不明不猜測。相同點位十分鐘冷卻。
- 這是方向及距離篩選，不是道路拓樸或車道匹配；相近平行道路仍可能符合條件，不能宣稱已完全排除。
- 尚需 Android/iPhone 實機驗證：開始/拒絕權限/停止、鎖屏十分鐘、前後與反向行駛、平行道路、靜止、GPS 失準、失去網路、系統終止、四小時到期。請由乘客操作，勿駕駛時測試操作。
- 未做真正會員或訂閱，未上架商店，未申請 Apple/Google 開發者帳戶。

平台依據：[Android location foreground service](https://developer.android.com/develop/background-work/services/fgs/service-types)、[Apple allowsBackgroundLocationUpdates](https://developer.apple.com/documentation/corelocation/cllocationmanager/allowsbackgroundlocationupdates)。
