import Foundation
import SwiftUI
import Combine

struct LogLine: Identifiable {
    let id = UUID()
    let time: Date
    let text: String

    var stamp: String {
        let formatter = DateFormatter()
        formatter.dateFormat = "HH:mm:ss"
        return formatter.string(from: time)
    }
}

enum ConnectionState: Equatable {
    case disconnected
    case connecting
    case connected

    var label: String {
        switch self {
        case .disconnected: return "未连接"
        case .connecting: return "连接中"
        case .connected: return "已连接"
        }
    }
}

/// 全局唯一的弹窗入口：RootView 用一个 `.sheet(item:)` 统一呈现，
/// 避免同一视图上叠加多个 sheet / fileImporter 把呈现上下文抢走。
enum AppSheet: Identifiable {
    case importer          // 系统文件选择器
    case apps              // 车机应用管理

    var id: String {
        switch self {
        case .importer: return "importer"
        case .apps: return "apps"
        }
    }
}

/// 全局状态：连接、清单、授权、日志
@MainActor
final class AppState: ObservableObject {

    // MARK: 已发布状态

    @Published var connection: ConnectionState = .disconnected
    @Published var deviceName: String = ""
    @Published var deviceAddress: String = ""

    @Published var manifest: Manifest?
    @Published var manifestSource: String = "内置"
    @Published var manifestError: String?

    @Published var logs: [LogLine] = []
    @Published var apps: [CarApps.Item] = []
    @Published var appsLoading = false

    @Published var licenseStatus = "未授权"
    @Published var licenseKey = ""
    @Published var licenseMessage = ""

    @Published var busyText: String? {
        didSet { busySeconds = 0 }
    }
    @Published var progress: Double = 0
    @Published var toast: String?

    @Published var platform: CarPlatform = CarPlatform.all[0]

    /// 底部 tab 选中项（0 连接 / 1 云端 / 2 商店 / 3 终端 / 4 我的）
    @Published var selectedTab = 0

    /// 当前要呈现的弹窗（全 App 只有这一个呈现点）
    @Published var sheet: AppSheet?

    /// 装本地 APK 前是否按平台序列号重签（安卓版签名页的等价能力）
    @Published var resignBeforeInstall = true

    // MARK: 内部

    let adb = AdbClient()

    var isConnected: Bool { connection == .connected }

    var isBusy: Bool { busyText != nil }

    init() {
        adb.onLog = { [weak self] message in
            Task { @MainActor in self?.append(message) }
        }
        adb.onConnectionLost = { [weak self] reason in
            Task { @MainActor in
                guard let self = self else { return }
                self.connection = .disconnected
                self.deviceName = ""
                self.append("连接断开：\(reason)")
                // 车机偶尔会主动断（这台定制 adbd 收到 host 的 CNXN 就会关流），
                // 不该让用户手动重连，能自己接回去就自己接。
                self.scheduleAutoReconnect()
            }
        }
        // 纯本地版：移除云端授权与清单加载
        // 供模拟器截图用：--platform=unit / 55p 等，正常启动走默认（梧桐）
        if let pid = LaunchArgs.value("platform") {
            platform = CarPlatform.byId(pid)
        }
        refreshSandboxApks()
        startBusyWatchdog()
        startConnectionWatch()
    }

    // MARK: 日志

    func append(_ text: String) {
        logs.append(LogLine(time: Date(), text: text))
        if logs.count > 500 {
            logs.removeFirst(logs.count - 500)
        }
    }

    func clearLogs() {
        logs.removeAll()
    }

    func showToast(_ text: String) {
        toast = text
        Task {
            try? await Task.sleep(nanoseconds: 2_200_000_000)
            if self.toast == text { self.toast = nil }
        }
    }

    // MARK: 连接

    func connectWiFi(ip: String, port: UInt16) async {
        guard !isBusy else { return }
        let target = ip.trimmingCharacters(in: .whitespaces)
        guard !target.isEmpty else {
            showToast("请输入车机 IP")
            return
        }
        connection = .connecting
        busyText = "正在连接 \(target):\(port)"
        defer { busyText = nil }

        do {
            try await adb.connect(host: target, port: port)
            connection = .connected
            deviceName = adb.deviceName.isEmpty ? target : adb.deviceName
            deviceAddress = "\(target):\(port)"
            lastTarget = (target, port)
            reconnectAttempts = 0
            append("已连接：\(deviceName)")
            await loadApps()
        } catch {
            connection = .disconnected
            let message = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            append("连接失败：\(message)")
            showToast(message)
        }
    }

    // MARK: 自动重连

    /// 上次成功连接的目标，断线后用来自动接回去
    private var lastTarget: (host: String, port: UInt16)?
    private var reconnectAttempts = 0

    /// 断线后自动重连，最多 3 次，间隔递增
    private func scheduleAutoReconnect() {
        guard let target = lastTarget, reconnectAttempts < 3, !isBusy else { return }
        reconnectAttempts += 1
        let delay = Double(reconnectAttempts) * 2.0
        append("将在 \(Int(delay)) 秒后自动重连（第 \(reconnectAttempts) 次）")
        Task { @MainActor [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(delay * 1_000_000_000))
            await self?.autoReconnect(target)
        }
    }

    private func autoReconnect(_ target: (host: String, port: UInt16)) async {
        guard connection != .connected else { return }
        do {
            try await adb.connect(host: target.host, port: target.port)
            connection = .connected
            deviceName = adb.deviceName.isEmpty ? target.host : adb.deviceName
            deviceAddress = "\(target.host):\(target.port)"
            reconnectAttempts = 0
            append("已自动重连：\(deviceAddress)")
            showToast("已自动重新连接")
            await loadApps()
        } catch {
            append("自动重连失败：\(error.localizedDescription)")
            scheduleAutoReconnect()
        }
    }

    func disconnect() {
        adb.disconnect()
        connection = .disconnected
        deviceName = ""
        deviceAddress = ""
        apps = []
        // 手动断开就不再自动重连
        lastTarget = nil
        reconnectAttempts = 0
    }

    func scanDevices() async -> [WifiDiscovery.Hit] {
        guard !isBusy else { return [] }
        busyText = "正在扫描局域网"
        defer { busyText = nil }
        let portText = WifiDiscovery.commonPorts.map { String($0) }.joined(separator: "/")
        append("开始扫描局域网（端口 \(portText)）")
        var hits = await WifiDiscovery.scan(ports: WifiDiscovery.commonPorts, timeout: 0.6)
        append("扫描到 \(hits.count) 个开放端口")
        if !hits.isEmpty {
            for index in hits.indices {
                let model = await WifiDiscovery.probe(ip: hits[index].ip, port: hits[index].port)
                hits[index].model = model
            }
        }
        return hits
    }

    // MARK: 清单

    private func loadBundledManifest() {
        do {
            manifest = try RemoteManifest.loadBundled()
            manifestSource = "内置"
        } catch {
            manifestError = error.localizedDescription
        }
    }

    func refreshManifest(silent: Bool = false) async {
        if !silent { busyText = "正在刷新云端清单" }
        defer { if !silent { busyText = nil } }
        do {
            let fresh = try await RemoteManifest.fetch()
            manifest = fresh
            manifestSource = "云端"
            manifestError = nil
            if !silent { showToast("清单已更新（\(fresh.files.count) 个应用）") }
        } catch {
            manifestError = error.localizedDescription
            if !silent {
                append("清单刷新失败：\(error.localizedDescription)，继续使用\(manifestSource)清单")
                showToast("刷新失败，使用\(manifestSource)清单")
            }
        }
    }

    /// 按当前平台过滤后的云端应用
    var platformFiles: [ManifestFile] {
        guard let manifest = manifest else { return [] }
        return manifest.files.filter { platform.matches(fileName: $0.name) }
    }

    /// 云端 APP：清单里除 DiPlay 商店安装包以外的全部应用，安装需要授权
    var cloudFiles: [ManifestFile] {
        platformFiles.filter { !$0.isStorePackage }
    }

    /// DiPlay 商店安装包（每平台一个），取自同一份云端清单，安装无需授权
    var storeFile: ManifestFile? {
        platformFiles.first { $0.isStorePackage }
    }

    // MARK: 授权判定

    /// 已授权 = 名单里有本机且授权码匹配、未过期
    var isLicensed: Bool {
        licenseStatus != "未授权"
    }

    static let licenseHint = "云端 APP 需要授权后才能安装，请到「我的」页激活"

    /// 纯本地版：无云端授权，留在当前页
    func goActivate() {
        // 无操作
    }

    // MARK: 安装

    func documentsDirectory() -> URL {
        let base = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        let dir = base.appendingPathComponent("DiPlay", isDirectory: true)
        if !FileManager.default.fileExists(atPath: dir.path) {
            try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        }
        // 对应安卓端 allowBackup=false：下载的 APK 与日志不进入 iCloud 备份
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        var mutableDir = dir
        try? mutableDir.setResourceValues(values)
        return dir
    }

    /// App 沙盒 Documents/DiPlay 里已有的安装包。
    /// App 开了 UIFileSharingEnabled，用户可在「文件」App 里把 APK 放进 DiPlay 目录，
    /// 这里就能直接选到——完全不依赖系统文件选择器，选取器出问题时是条兜底路。
    @Published var sandboxApks: [URL] = []

    func refreshSandboxApks() {
        let dir = documentsDirectory()
        let items = (try? FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil)) ?? []
        sandboxApks = items
            .filter { $0.pathExtension.lowercased() == "apk" }
            .sorted { $0.lastPathComponent < $1.lastPathComponent }
    }

    /// 从云端安装（云端 APP 默认需要授权；DiPlay 商店包走 requireLicense=false）
    func installCloudFile(_ file: ManifestFile, requireLicense: Bool = true) async {
        guard let manifest = manifest else { return }
        guard isConnected, adb.isConnected else {
            showToast("车机连接已断开，请重新连接")
            return
        }
        guard !isBusy else { return }
        if requireLicense && !isLicensed {
            append("已拦截安装 \(file.name)：未授权")
            showToast(AppState.licenseHint)
            return
        }

        busyText = "下载 \(file.displayName)"
        progress = 0
        defer { busyText = nil; progress = 0 }

        let dest = documentsDirectory().appendingPathComponent(file.name)
        do {
            if !FileManager.default.fileExists(atPath: dest.path) {
                append("开始下载 \(file.name)（\(formatSize(file.size))）")
                try await CloudApk.download(manifest: manifest, file: file, dest: dest) { value in
                    Task { @MainActor in self.progress = value }
                }
                append("下载并解密完成")
            } else {
                append("本地已有 \(file.name)，跳过下载")
            }

            busyText = "安装 \(file.displayName)"
            let outcome = try await adb.installApk(localURL: dest, pkg: file.pkg) { value in
                Task { @MainActor in self.progress = value }
            }
            switch outcome {
            case .success:
                append("安装成功：\(file.name)")
                showToast("安装成功")
                await loadApps()
            case .failed(let reason):
                append("安装失败：\(file.name)（\(reason)）")
                showToast("安装失败：\(reason)")
            }
        } catch {
            let message = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            append("安装失败：\(message)")
            showToast(message)
        }
    }

    /// 商店页：装 DiPlay 商店安装包，免授权
    func installStore() async {
        guard let file = storeFile else {
            showToast("清单里没有当前平台的商店安装包")
            return
        }
        await installCloudFile(file, requireLicense: false)
    }

    /// 安装本地选择的 APK
    func installLocalApk(url: URL) async {
        guard isConnected, adb.isConnected else {
            showToast("车机连接已断开，请重新连接")
            return
        }
        guard !isBusy else { return }

        busyText = "读取安装包"
        defer { busyText = nil; progress = 0 }

        // 安全作用域资源需要先复制进沙盒
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }

        // 本地文件名可能带首尾空格（QQ 下载常见），先洗掉再进沙盒
        let rawName = url.lastPathComponent.trimmingCharacters(in: .whitespacesAndNewlines)
        let dest = documentsDirectory().appendingPathComponent(rawName.isEmpty ? "install.apk" : rawName)
        do {
            // 源本来就在沙盒 Documents/DiPlay 里（走「App 目录」入口），别把自己拷给自己
            if url.standardizedFileURL != dest.standardizedFileURL {
                if FileManager.default.fileExists(atPath: dest.path) {
                    try? FileManager.default.removeItem(at: dest)
                }
                try FileManager.default.copyItem(at: url, to: dest)
                refreshSandboxApks()
            }
        } catch {
            append("复制安装包失败：\(error.localizedDescription)")
            showToast("无法读取该文件")
            return
        }

        let info = ApkParser.parse(url: dest)
        if !info.packageName.isEmpty {
            append("安装包：\(info.packageName) \(info.versionName)")
        }

        // 重签名：车机按证书序列号区分平台，签名不符会被拒装或覆盖失败
        var installURL = dest
        if resignBeforeInstall {
            busyText = "重签名（\(platform.name)）"
            do {
                let serial = platform.serial
                let signed = try await Task.detached(priority: .userInitiated) {
                    // ★ 用内存映射读源文件：80MB 的包全量拷贝进内存，
                    // 再叠加签名中间产物，峰值能到几百 MB，容易被系统杀掉（App 直接退回桌面）。
                    try ApkSigner.resign(apk: try Data(contentsOf: dest, options: .mappedIfSafe), serialHex: serial)
                }.value
                let base = dest.deletingPathExtension().lastPathComponent
                    .trimmingCharacters(in: .whitespacesAndNewlines)
                let out = dest.deletingLastPathComponent()
                    .appendingPathComponent("\(base.isEmpty ? "install" : base)-\(platform.id).apk")
                try? FileManager.default.removeItem(at: out)
                try signed.data.write(to: out)
                installURL = out
                refreshSandboxApks()
                append("已重签：序列号 \(signed.serialHex)，\(signed.entryCount) 项（STORED \(signed.storedCount)）")
            } catch {
                let message = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
                append("重签名失败：\(message)")
                showToast("重签名失败，已放弃安装")
                return
            }
        }

        busyText = "安装 \(installURL.lastPathComponent)"
        do {
            let outcome = try await adb.installApk(localURL: installURL, pkg: info.packageName) { value in
                Task { @MainActor in self.progress = value }
            }
            switch outcome {
            case .success:
                append("安装成功：\(installURL.lastPathComponent)")
                showToast("安装成功")
                await loadApps()
            case .failed(let reason):
                append("安装失败：\(installURL.lastPathComponent)（\(reason)）")
                showToast("安装失败：\(reason)")
            }
        } catch {
            let message = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            append("安装失败：\(message)")
            showToast(message)
        }
    }

    // MARK: 应用列表

    func loadApps() async {
        guard isConnected else { return }
        appsLoading = true
        defer { appsLoading = false }
        // 最多等 20 秒：车机偶尔不回命令，不能让界面一直挂着
        let client = adb
        let list = await withTaskGroup(of: [CarApps.Item]?.self, returning: [CarApps.Item]?.self) { group -> [CarApps.Item]? in
            group.addTask { await CarApps.list(adb: client, includeSystem: false) }
            group.addTask {
                try? await Task.sleep(nanoseconds: 20_000_000_000)
                return nil
            }
            let first = await group.next() ?? nil
            group.cancelAll()
            return first
        } ?? []
        apps = list
        append("车机三方应用 \(list.count) 个")
    }

    func launchApp(_ item: CarApps.Item) async {
        let out = await CarApps.launch(adb: adb, pkg: item.pkg)
        append("启动 \(item.pkg)：\(out)")
        showToast(out.contains("Events injected") ? "已发送启动指令" : "启动输出见日志")
    }

    func uninstallApp(_ item: CarApps.Item) async {
        let out = await CarApps.uninstall(adb: adb, pkg: item.pkg)
        append("卸载 \(item.pkg)：\(out)")
        showToast(out.contains("Success") ? "已卸载" : "卸载失败")
        await loadApps()
    }

    /// 当前操作已经持续了多少秒（看门狗用）
    private var busySeconds = 0
    /// 看门狗定时器（要持有引用，否则会被释放）
    private var busyWatchdog: DispatchSourceTimer?
    /// 连接状态巡检定时器
    private var connectionWatch: DispatchSourceTimer?

    /// 定期核对「界面显示的连接状态」与「adb 实际连接状态」，
    /// 不一致就纠正 —— 否则会出现"界面显示已连接、其实早断了"，后续操作全卡死。
    private func startConnectionWatch() {
        let timer = DispatchSource.makeTimerSource(queue: DispatchQueue(label: "conn.watch"))
        timer.schedule(deadline: .now() + 3, repeating: 3)
        timer.setEventHandler { [weak self] in
            DispatchQueue.main.async {
                guard let self = self else { return }
                let live = self.adb.isConnected
                if live && self.connection == .disconnected {
                    self.connection = .connected
                    self.append("连接已恢复")
                } else if !live && self.connection == .connected {
                    self.connection = .disconnected
                    self.append("车机连接已断开")
                }
            }
        }
        timer.resume()
        connectionWatch = timer
    }

    /// 用户点了「取消等待」：收起浮层，后台任务跑完自然结束
    func cancelBusy() {
        append("已取消等待")
        busyText = nil
        progress = 0
    }

    /// 看门狗：任何操作超过 90 秒没结束就强制解锁界面，
    /// 避免车机不回命令时界面一直卡在忙碌浮层上。
    /// 用后台定时器而不是主线程 Task —— 主线程被阻塞时 Task 根本跑不起来。
    private func startBusyWatchdog() {
        let timer = DispatchSource.makeTimerSource(queue: DispatchQueue(label: "busy.watchdog"))
        timer.schedule(deadline: .now() + 5, repeating: 5)
        timer.setEventHandler { [weak self] in
            DispatchQueue.main.async {
                guard let self = self, self.busyText != nil else { return }
                self.busySeconds += 5
                if self.busySeconds >= 90 {
                    self.append("操作超过 90 秒没有结束，已自动解除忙碌状态")
                    self.busyText = nil
                    self.progress = 0
                }
            }
        }
        timer.resume()
        busyWatchdog = timer
    }

    // MARK: 授权

    func refreshLicense(silent: Bool = false) async {
        do {
            let list = try await License.fetchList()
            updateLicense(list)
        } catch {
            if let cached = try? License.cachedList() {
                updateLicense(cached)
            }
            if !silent {
                append("授权名单刷新失败：\(error.localizedDescription)")
            }
        }
    }

    private func updateLicense(_ list: [String: License.Entry]) {
        licenseStatus = License.statusText(licenses: list, key: licenseKey)
        if let reason = License.check(licenses: list, inputKey: licenseKey) {
            licenseMessage = reason
        } else {
            licenseMessage = ""
        }
    }

    func activate(_ key: String) async {
        licenseKey = key
        License.saveKey(key)
        await refreshLicense()
        if licenseMessage.isEmpty {
            showToast("授权成功：\(licenseStatus)")
        } else {
            showToast(licenseMessage)
        }
    }

    // MARK: 工具

    func formatSize(_ bytes: Int64) -> String {
        if bytes < 1024 * 1024 { return String(format: "%.0f KB", Double(bytes) / 1024) }
        let mb = Double(bytes) / 1024 / 1024
        if mb >= 1024 { return String(format: "%.2f GB", mb / 1024) }
        return String(format: "%.1f MB", mb)
    }
}
