import SwiftUI
import UniformTypeIdentifiers

struct HomeView: View {
    @EnvironmentObject private var state: AppState

    @State private var ip = ""
    @State private var port = "5555"
    @State private var hits: [WifiDiscovery.Hit] = []
    @State private var scanning = false
    @State private var showManual = false

    private var appVersion: String {
        let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "1.0"
        let build = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "1"
        return "版本 \(version) (\(build))"
    }

    var body: some View {
        NavigationView {
            ScrollView {
                VStack(spacing: 16) {
                    header
                    connectionCard
                    wifiCard
                    localInstallCard
                    sandboxCard
                    limitationCard
                }
                .padding(16)
                .padding(.bottom, 24)
            }
            .background(Theme.pageBackground.ignoresSafeArea())
            .navigationBarHidden(true)
        }
        .navigationViewStyle(.stack)
    }

    // MARK: 顶部

    private var header: some View {
        HStack(alignment: .center, spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                Text("DiPlay 工具箱")
                    .font(.system(size: 26, weight: .bold))
                Text(appVersion + " · 制作人 智能化小安")
                    .font(.system(size: 12))
                    .foregroundColor(Theme.textSecondary)
            }
            Spacer()
            StatusPill(text: state.connection.label, color: state.isConnected ? Theme.ok : Theme.textSecondary)
        }
        .padding(.top, 8)
    }

    // MARK: 连接状态

    private var connectionCard: some View {
        Card {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Image(systemName: state.isConnected ? "wifi" : "wifi.slash")
                        .font(.system(size: 18, weight: .semibold))
                        .foregroundColor(state.isConnected ? Theme.ok : Theme.textSecondary)
                    Text(state.isConnected ? (state.deviceName.isEmpty ? "车机已连接" : state.deviceName) : "尚未连接车机")
                        .font(.system(size: 16, weight: .semibold))
                    Spacer()
                }

                if state.isConnected {
                    KeyValueRow(key: "地址", value: state.deviceAddress, mono: true)
                    KeyValueRow(key: "已装三方应用", value: "\(state.apps.count) 个")
                    Button {
                        state.sheet = .apps
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: "square.stack.3d.up")
                            Text("车机应用管理")
                        }
                    }
                    .buttonStyle(SecondaryButtonStyle())
                    Button {
                        state.disconnect()
                    } label: {
                        Text("断开连接")
                    }
                    .buttonStyle(SecondaryButtonStyle())
                } else {
                    Text("iOS 无法通过 USB 直连车机，请先让车机开启无线调试，再用下方方式连接。")
                        .font(.system(size: 13))
                        .foregroundColor(Theme.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    // MARK: 无线连接

    private var wifiCard: some View {
        Card {
            VStack(alignment: .leading, spacing: 14) {
                SectionTitle(text: "无线连接")

                HStack(spacing: 10) {
                    TextField("车机 IP，例如 192.168.1.20", text: $ip)
                        .keyboardType(.numbersAndPunctuation)
                        .textFieldStyle(.plain)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .padding(.horizontal, 12)
                        .padding(.vertical, 11)
                        .background(Theme.fill)
                        .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))

                    TextField("端口", text: $port)
                        .keyboardType(.numberPad)
                        .textFieldStyle(.plain)
                        .multilineTextAlignment(.center)
                        .frame(width: 66)
                        .padding(.vertical, 11)
                        .background(Theme.fill)
                        .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                }

                HStack(spacing: 10) {
                    Button {
                        Task {
                            let value = UInt16(port) ?? 5555
                            await state.connectWiFi(ip: ip, port: value)
                        }
                    } label: {
                        Text(state.connection == .connecting ? "连接中…" : "连接")
                    }
                    .buttonStyle(PrimaryButtonStyle(enabled: !state.isBusy))
                    .disabled(state.isBusy)

                    Button {
                        Task { await runScan() }
                    } label: {
                        Text(scanning ? "扫描中…" : "扫描局域网")
                    }
                    .buttonStyle(SecondaryButtonStyle(enabled: !state.isBusy))
                    .frame(width: 118)
                    .disabled(state.isBusy)
                }

                if !hits.isEmpty {
                    VStack(spacing: 0) {
                        ForEach(hits) { hit in
                            Button {
                                ip = hit.ip
                                port = String(hit.port)
                                Task { await state.connectWiFi(ip: hit.ip, port: UInt16(hit.port) ?? 5555) }
                            } label: {
                                HStack(spacing: 10) {
                                    Image(systemName: "car.side")
                                        .foregroundColor(Theme.accent)
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(hit.title)
                                            .font(.system(size: 14, weight: .medium))
                                            .foregroundColor(.primary)
                                        Text("\(hit.ip):\(hit.port)")
                                            .font(.system(size: 12, design: .monospaced))
                                            .foregroundColor(Theme.textSecondary)
                                    }
                                    Spacer()
                                    Image(systemName: "chevron.right")
                                        .font(.system(size: 12, weight: .semibold))
                                        .foregroundColor(Theme.textSecondary)
                                }
                                .padding(.vertical, 9)
                            }
                            if hit.id != hits.last?.id {
                                Divider()
                            }
                        }
                    }
                    .padding(.horizontal, 12)
                    .background(Theme.fill)
                    .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                }

                DisclosureGroup(isExpanded: $showManual) {
                    VStack(alignment: .leading, spacing: 8) {
                        Text("1. 先用安卓手机或电脑通过 USB 连上车机")
                        Text("2. 在终端执行：setprop service.adb.tcp.port 5555")
                        Text("3. 再执行：stop adbd; start adbd")
                        Text("4. 回到本页输入车机 IP 点连接")
                        Text("首次连接车机会弹出「允许调试」，点允许即可。")
                            .foregroundColor(Theme.warn)
                    }
                    .font(.system(size: 13))
                    .foregroundColor(Theme.textSecondary)
                    .padding(.top, 8)
                    .fixedSize(horizontal: false, vertical: true)
                } label: {
                    Text("车机没开无线调试？")
                        .font(.system(size: 13, weight: .medium))
                        .foregroundColor(Theme.accent)
                }
            }
        }
    }

    private func runScan() async {
        scanning = true
        hits = await state.scanDevices()
        scanning = false
        if hits.isEmpty {
            state.showToast("没有发现开放 5555 端口的车机")
        }
    }

    // MARK: 本地安装

    private var localInstallCard: some View {
        Card {
            VStack(alignment: .leading, spacing: 12) {
                SectionTitle(text: "安装本地 APK")

                Toggle(isOn: $state.resignBeforeInstall) {
                    Text("安装前重签名")
                        .font(.system(size: 14, weight: .medium))
                }
                .tint(Theme.accent)

                if state.resignBeforeInstall {
                    HStack(spacing: 8) {
                        Text("平台")
                            .font(.system(size: 13))
                            .foregroundColor(Theme.textSecondary)
                        Menu {
                            ForEach(CarPlatform.all) { p in
                                Button {
                                    state.platform = p
                                } label: {
                                    if p.id == state.platform.id {
                                        Label(p.name, systemImage: "checkmark")
                                    } else {
                                        Text(p.name)
                                    }
                                }
                            }
                        } label: {
                            HStack(spacing: 4) {
                                Text(state.platform.name)
                                    .font(.system(size: 13, weight: .semibold))
                                Image(systemName: "chevron.up.chevron.down")
                                    .font(.system(size: 10))
                            }
                        }
                        Spacer()
                    }
                }

                if !state.resignBeforeInstall {
                    Text("从「文件」里选一个 APK，推送到车机并安装。安装包会先复制进 App 沙盒。")
                        .font(.system(size: 13))
                        .foregroundColor(Theme.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }

                Button {
                    state.sheet = .importer
                } label: {
                    HStack(spacing: 6) {
                        Image(systemName: "doc.badge.plus")
                        Text("选择 APK 文件")
                    }
                }
                .buttonStyle(PrimaryButtonStyle(enabled: state.isConnected && !state.isBusy))
                .disabled(!state.isConnected || state.isBusy)
            }
        }
    }

    // MARK: 沙盒里的安装包（选取器出问题时也能装）

    @ViewBuilder
    private var sandboxCard: some View {
        if !state.sandboxApks.isEmpty {
            Card {
                VStack(alignment: .leading, spacing: 12) {
                    SectionTitle(text: "App 目录里的安装包")

                    ForEach(state.sandboxApks, id: \.path) { url in
                        HStack(spacing: 12) {
                            Image(systemName: "shippingbox.fill")
                                .foregroundColor(Theme.accent)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(url.lastPathComponent)
                                    .font(.system(size: 14, weight: .medium))
                                    .lineLimit(1)
                                    .truncationMode(.middle)
                                Text(state.formatSize(fileSize(url)))
                                    .font(.system(size: 11))
                                    .foregroundColor(Theme.textSecondary)
                            }
                            Spacer(minLength: 6)
                            Button {
                                Task { await state.installLocalApk(url: url) }
                            } label: {
                                Text("安装")
                                    .font(.system(size: 13, weight: .semibold))
                                    .foregroundColor(state.isConnected && !state.isBusy ? .white : Theme.textSecondary)
                                    .padding(.horizontal, 14)
                                    .padding(.vertical, 7)
                                    .background(state.isConnected && !state.isBusy ? Theme.accent : Theme.fill)
                                    .clipShape(Capsule())
                            }
                            .disabled(!state.isConnected || state.isBusy)
                        }
                    }

                    Text("「文件」App 里把 APK 放进「DiPlay工具箱」文件夹，就会出现在这里。")
                        .font(.system(size: 12))
                        .foregroundColor(Theme.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    private func fileSize(_ url: URL) -> Int64 {
        let values = try? url.resourceValues(forKeys: [.fileSizeKey])
        return Int64(values?.fileSize ?? 0)
    }

    // MARK: 能力说明

    private var limitationCard: some View {
        Card {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 6) {
                    Image(systemName: "info.circle")
                        .foregroundColor(Theme.warn)
                    Text("iOS 版与安卓版的差别")
                        .font(.system(size: 14, weight: .semibold))
                }
                Text("• 连接方式只有无线 ADB，USB 直连受 iOS 系统限制不可用\n• 授权设备码按 iOS 设备生成，与安卓版不同，需要单独申请")
                    .font(.system(size: 13))
                    .foregroundColor(Theme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}
