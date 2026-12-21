import SwiftUI
import CoreLocation
import UserNotifications

@main struct Miracle77App: App {
    @StateObject private var reminder = Reminder()
    var body: some Scene {
        WindowGroup {
            ScrollView {
                VStack(alignment: .leading, spacing: 22) {
                    Text("奇蹟77｜背景提醒測試版").font(.title.bold())
                    Text("先在此頁啟動，再切換 App 或鎖屏。僅使用免費核心科技執法資料。位置只在手機內計算，不上傳、不保存。")
                    Text("前方 250 公尺、精度 30 公尺內、速度至少 9 km/h 且官方明確方向吻合才通知。平行道路與匝道仍可能誤判，並非導航。資料未完整收齊。")
                    Button("下載資料並開始背景提醒") { reminder.start() }
                        .buttonStyle(.borderedProminent).disabled(reminder.active)
                    Button("停止定位與提醒", role: .destructive) { reminder.stop() }
                    Text(reminder.status).accessibilityIdentifier("reminder-status")
                    Text("單次最多 4 小時。強制關閉 App 或系統終止後須手動重啟。首次請允許精確定位與通知；專注模式或通知設定可能影響聲音。")
                        .font(.footnote).foregroundStyle(.secondary)
                    Link("開啟網站地圖", destination: URL(string: "https://miracle77-web.s3.us-east-1.amazonaws.com/map.html")!)
                }.padding(24)
            }
        }
    }
}

final class Reminder: NSObject, ObservableObject, CLLocationManagerDelegate, UNUserNotificationCenterDelegate {
    @Published var status = "尚未啟動"
    @Published var active = false
    private let manager = CLLocationManager()
    private var points: [[String: Any]] = []
    private var alerted: [String: Date] = [:]
    private var task: Task<Void, Never>?
    private var expiry: Timer?
    private var generation = 0
    override init() {
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyBestForNavigation
        manager.distanceFilter = 5
        manager.activityType = .automotiveNavigation
        manager.pausesLocationUpdatesAutomatically = false
        manager.showsBackgroundLocationIndicator = true
        UNUserNotificationCenter.current().delegate = self
    }
    func start() {
        guard !active else { return }
        active = true; generation += 1
        status = "請允許精確定位與通知。"
        manager.requestAlwaysAuthorization()
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { allowed, _ in
            DispatchQueue.main.async {
                guard self.active else { return }
                if !allowed { self.stop(); self.status = "通知未授權；提醒未啟動。" }
                else { self.loadIfAuthorized() }
            }
        }
    }
    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        guard active else { return }
        if manager.authorizationStatus == .denied || manager.authorizationStatus == .restricted {
            stop(); status = "定位未授權；請到設定允許精確定位。"
        } else { loadIfAuthorized() }
    }
    private func loadIfAuthorized() {
        guard active, task == nil, points.isEmpty,
              [.authorizedAlways, .authorizedWhenInUse].contains(manager.authorizationStatus) else { return }
        guard manager.accuracyAuthorization == .fullAccuracy else {
            stop(); status = "需開啟精確位置，才能判斷前方點位。"; return
        }
        let token = generation
        status = "下載官方已收錄核心資料中…"
        task = Task { @MainActor in
            do {
                let url = URL(string: "https://l2thp552lo6l5l5smr3gqfhdqe0mohmf.lambda-url.us-east-1.on.aws/")!
                var request = URLRequest(url: url); request.timeoutInterval = 30
                let (data, response) = try await URLSession.shared.data(for: request)
                guard (response as? HTTPURLResponse)?.statusCode == 200, data.count <= 5_000_000,
                      let rows = try JSONSerialization.jsonObject(with: data) as? [[String: Any]] else {
                    throw URLError(.badServerResponse)
                }
                let selected = rows.filter { p in
                    let type = p["type"] as? String ?? ""
                    let state = p["operational_status"] as? String ?? ""
                    let lat = Double("\(p["latitude"] ?? "")") ?? 0
                    let lon = Double("\(p["longitude"] ?? "")") ?? 0
                    return p["coordinate_status"] as? String == "verified" && p["record_role"] as? String != "group" &&
                        (p["geometry_type"] as? String ?? "Point") == "Point" && !["planned", "announcement_only"].contains(state) &&
                        !(type.contains("測速") && !type.contains("多功能") && !type.contains("租賃")) &&
                        (21...27).contains(lat) && (118...123).contains(lon)
                }
                guard !Task.isCancelled, self.active, token == self.generation else { return }
                guard !selected.isEmpty else { throw URLError(.cannotParseResponse) }
                self.points = selected
                self.manager.allowsBackgroundLocationUpdates = true
                self.manager.startUpdatingLocation()
                self.status = "已載入 \(selected.count) 處核心點位，等待 GPS；可鎖屏使用。"
                self.expiry = Timer.scheduledTimer(withTimeInterval: 14400, repeats: false) { _ in self.stop() }
            } catch {
                guard token == self.generation else { return }
                self.stop(); self.status = "資料下載失敗；請確認 Learner Lab 與網路後重試。"
            }
        }
    }
    func stop() {
        generation += 1; active = false
        task?.cancel(); task = nil
        expiry?.invalidate(); expiry = nil
        manager.stopUpdatingLocation(); manager.allowsBackgroundLocationUpdates = false
        points.removeAll(); alerted.removeAll(); status = "已停止定位與提醒"
        UNUserNotificationCenter.current().removePendingNotificationRequests(withIdentifiers: ["approach"])
    }
    private func angle(_ a: Double, _ b: Double) -> Double {
        abs((a-b+540).truncatingRemainder(dividingBy: 360)-180)
    }
    private func travelHeading(_ value: String) -> Double? {
        let names = ["北", "東北", "東", "東南", "南", "西南", "西", "西北"]
        var text = value.replacingOccurrences(of: " ", with: "")
        if text.hasPrefix("由") || text.hasPrefix("自") { text.removeFirst() }
        for i in 0..<8 { for separator in ["往", "向"] {
            if text == names[(i+4)%8]+separator+names[i] { return Double(i)*45 }
        }}
        return nil
    }
    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard active, let here = locations.last else { return }
        guard abs(here.timestamp.timeIntervalSinceNow) <= 15, here.horizontalAccuracy >= 0,
              here.horizontalAccuracy <= 30, here.course >= 0, here.speed >= 2.5 else {
            status = "等待可靠行進方向與精確定位；靜止、方向不明時不發聲。"; return
        }
        var best: (String, String, Double)?
        for p in points {
            guard let lat = Double("\(p["latitude"] ?? "")"), let lon = Double("\(p["longitude"] ?? "")"),
                  let travel = travelHeading(p["direction"] as? String ?? "") else { continue }
            let target = CLLocation(latitude: lat, longitude: lon)
            let distance = here.distance(from: target)
            guard distance <= 250 else { continue }
            let phi1 = here.coordinate.latitude * .pi/180, phi2 = lat * .pi/180
            let dl = (lon-here.coordinate.longitude) * .pi/180
            let bearing = atan2(sin(dl)*cos(phi2), cos(phi1)*sin(phi2)-sin(phi1)*cos(phi2)*cos(dl))*180 / .pi
            let delta = angle(here.course, (bearing+360).truncatingRemainder(dividingBy: 360))
            guard delta <= 45, distance*abs(sin(delta * .pi/180)) <= 25, angle(travel, here.course) <= 60 else { continue }
            let place = p["location"] as? String ?? "科技執法"
            let id = p["id"] as? String ?? place
            if best == nil || distance < best!.2 { best = (id, place, distance) }
        }
        status = "背景定位中｜GPS 精度 \(Int(here.horizontalAccuracy)) m；只提醒符合方向的前方候選。"
        guard let point = best, Date().timeIntervalSince(alerted[point.0] ?? .distantPast) >= 600 else { return }
        alerted[point.0] = Date()
        let content = UNMutableNotificationContent()
        content.title = "前方科技執法候選"
        content.body = "\(point.1)，約 \(Int(point.2)) 公尺。方向吻合，仍請確認現場道路。"
        content.sound = .default
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: "approach", content: content, trigger: nil))
    }
    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        if (error as? CLError)?.code == .denied { stop(); status = "定位權限已關閉，提醒已停止。" }
        else { status = "暫時無法定位，等待 GPS 恢復。" }
    }
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .sound])
    }
}
