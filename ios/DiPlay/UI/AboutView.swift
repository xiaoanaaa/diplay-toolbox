import SwiftUI
import UIKit

struct AboutView: View {
    @EnvironmentObject private var state: AppState

    @State private var inputKey = ""
    /// 弹窗统一入口：同一视图挂多个 .sheet 会互相抢呈现上下文（只留最后一个能弹）
    @State private var sheet: AboutSheet?

    @State private var checking = false
    @State private var checkResult: String?
    @State private var updateInfo: AppUpdate.Info?

    private var appVersion: String {
        let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "1.0"
        let build = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "1"
        return "\(version) (\(build))"
    }

    var body: some View {
        NavigationView {
            ScrollView {
                VStack(spacing: 14) {
                    licenseCard
                    logCard
                    aboutCard
                }
                .padding(16)
                .padding(.bottom, 24)
            }
            .background(Theme.pageBackground.ignoresSafeArea())
            .navigationTitle("我的")
            .navigationBarTitleDisplayMode(.large)
        }
        .navigationViewStyle(.stack)
        .sheet(item: $sheet) { item in
            switch item {
            case .logs:
                LogSheet()
                    .environmentObject(state)
            case .disclaimer:
                DisclaimerSheet()
            case .notes(let info):
                UpdateSheet(info: info)
            }
        }
        .onAppear {
            inputKey = state.licenseKey
        }
    }

    /// 拉取签名更新清单并比对版本。iOS 版只做提示，不下载安装包。
    @MainActor
    private func checkUpdate() async {
        checking = true
        checkResult = nil
        defer { checking = false }
        do {
            let info = try await AppUpdate.fetch()
            updateInfo = info
            let local = AppUpdate.localVersion
            let localCode = AppUpdate.localVersionCode
            if AppUpdate.isNewer(info) {
                checkResult = "有新版 \(info.version)"
                state.append("检测到安卓端新版 \(info.version)（vc\(info.versionCode)），本机 iOS 版 \(local)（vc\(localCode)）")
                sheet = .notes(info)
            } else {
                checkResult = "已是最新版本"
                if let info = updateInfo { sheet = .notes(info) }
            }
        } catch {
            let reason = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            checkResult = "检查失败"
            state.showToast("检查更新失败：\(reason)")
        }
    }

    // MARK: 授权

    private var licenseCard: some View {
        Card {
            VStack(alignment: .leading, spacing: 14) {
                HStack {
                    Text("功能授权")
                        .font(.system(size: 14, weight: .semibold))
                    Spacer()
                    StatusPill(text: state.licenseStatus,
                               color: state.licenseStatus == "未授权" ? Theme.warn : Theme.ok)
                }

                VStack(alignment: .leading, spacing: 6) {
                    Text("本机设备码")
                        .font(.system(size: 12))
                        .foregroundColor(Theme.textSecondary)
                    HStack {
                        Text(License.deviceCode)
                            .font(.system(size: 16, weight: .semibold, design: .monospaced))
                        Spacer()
                        Button {
                            UIPasteboard.general.string = License.deviceCode
                            state.showToast("设备码已复制")
                        } label: {
                            Image(systemName: "doc.on.doc")
                                .font(.system(size: 13))
                        }
                    }
                }
                .padding(12)
                .background(Theme.fill)
                .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))

                HStack(spacing: 10) {
                    TextField("输入 16 位授权码", text: $inputKey)
                        .font(.system(size: 15, design: .monospaced))
                        .textInputAutocapitalization(.characters)
                        .autocorrectionDisabled()
                        .padding(.horizontal, 12)
                        .padding(.vertical, 11)
                        .background(Theme.fill)
                        .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))

                    Button {
                        Task { await state.activate(inputKey) }
                    } label: {
                        Text("激活")
                            .font(.system(size: 14, weight: .semibold))
                            .foregroundColor(.white)
                            .frame(width: 62, height: 42)
                            .background(Theme.accent)
                            .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                    }
                    .disabled(state.isBusy)
                }

                if !state.licenseMessage.isEmpty {
                    Text(state.licenseMessage)
                        .font(.system(size: 12))
                        .foregroundColor(Theme.warn)
                }

                HStack(spacing: 10) {
                    Button {
                        Task { await state.refreshLicense() }
                    } label: {
                        Text("刷新授权")
                    }
                    .buttonStyle(SecondaryButtonStyle())

                    Text("获取授权：请联系「抖音-智能化小安」，说明设备码后获取授权码。")
                        .font(.system(size: 13, weight: .medium))
                        .foregroundColor(Theme.accent)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 12)
                }

                Text("iOS 版设备码与安卓版不通用，需要在发码时单独登记。")
                    .font(.system(size: 11))
                    .foregroundColor(Theme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    // MARK: 日志

    private var logCard: some View {
        Card {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text("运行日志")
                        .font(.system(size: 14, weight: .semibold))
                    Spacer()
                    Text("\(state.logs.count) 条")
                        .font(.system(size: 12))
                        .foregroundColor(Theme.textSecondary)
                }
                if let last = state.logs.last {
                    Text("\(last.stamp)  \(last.text)")
                        .font(.system(size: 12, design: .monospaced))
                        .foregroundColor(Theme.textSecondary)
                        .lineLimit(2)
                }
                Button {
                    sheet = .logs
                } label: {
                    Text("查看全部日志")
                }
                .buttonStyle(SecondaryButtonStyle())
            }
        }
    }

    // MARK: 关于

    private var aboutCard: some View {
        Card {
            VStack(alignment: .leading, spacing: 10) {
                Text("关于")
                    .font(.system(size: 14, weight: .semibold))
                KeyValueRow(key: "版本", value: appVersion)
                KeyValueRow(key: "制作人", value: "智能化小安")
                KeyValueRow(key: "连接方式", value: "无线 ADB (TCP)")
                Divider()
                Divider()
                Button {
                    sheet = .disclaimer
                } label: {
                    HStack {
                        Text("使用须知与免责声明")
                            .font(.system(size: 14))
                            .foregroundColor(.primary)
                        Spacer()
                        Image(systemName: "chevron.right")
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundColor(Theme.textSecondary)
                    }
                }
            }
        }
    }
}

// MARK: - 日志页

struct LogSheet: View {
    @EnvironmentObject private var state: AppState
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationView {
            ScrollView {
                VStack(alignment: .leading, spacing: 4) {
                    ForEach(state.logs) { line in
                        HStack(alignment: .top, spacing: 8) {
                            Text(line.stamp)
                                .foregroundColor(Theme.textSecondary)
                            Text(line.text)
                                .frame(maxWidth: .infinity, alignment: .leading)
                        }
                        .font(.system(size: 12, design: .monospaced))
                    }
                }
                .padding(14)
            }
            .navigationTitle("运行日志")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarLeading) {
                    HStack(spacing: 12) {
                        Button("清空") { state.clearLogs() }
                        Button("复制") {
                            UIPasteboard.general.string = state.logs
                                .map { "\($0.stamp)  \($0.text)" }
                                .joined(separator: "\n")
                            state.showToast("日志已复制，粘贴给开发者即可")
                        }
                    }
                }
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button("完成") { dismiss() }
                }
            }
        }
        .navigationViewStyle(.stack)
    }
}

// MARK: - 更新内容

struct UpdateSheet: View {
    let info: AppUpdate.Info

    @Environment(\.dismiss) private var dismiss

    private var localVersion: String {
        let v = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0"
        let b = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "0"
        return "\(v) (\(b))"
    }

    private var remoteVersion: String {
        "\(info.version) (vc\(info.versionCode))"
    }

    /// 【】内的文字加粗，与安卓端说明弹窗规则一致
    private func styledNotes(_ text: String) -> AttributedString {
        var out = AttributedString()
        var current = ""
        var isBold = false

        func flush() {
            guard !current.isEmpty else { return }
            var piece = AttributedString(current)
            if isBold {
                piece.inlinePresentationIntent = .stronglyEmphasized
            }
            out += piece
            current = ""
        }

        for ch in text {
            if ch == "【" {
                flush()
                isBold = true
            } else if ch == "】" {
                flush()
                isBold = false
            } else {
                current.append(ch)
            }
        }
        flush()
        return out
    }

    var body: some View {
        NavigationView {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    VStack(alignment: .leading, spacing: 8) {
                        KeyValueRow(key: "本机 iOS 版", value: localVersion)
                        KeyValueRow(key: "云端最新", value: remoteVersion)
                    }
                    .padding(14)
                    .background(Theme.fill)
                    .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))

                    if info.notes.isEmpty {
                        Text("这一版没有具体更新说明。")
                            .font(.system(size: 14))
                            .foregroundColor(Theme.textSecondary)
                    } else {
                        Text(styledNotes(info.notes))
                            .font(.system(size: 14))
                            .lineSpacing(6)
                            .fixedSize(horizontal: false, vertical: true)
                    }

                    Text("iOS 版不能自行安装新版本，也不会下载安卓安装包。需要新版本时请用新版 ipa 重新自签安装。")
                        .font(.system(size: 11))
                        .foregroundColor(Theme.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(20)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .navigationTitle("更新内容")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button("完成") { dismiss() }
                }
            }
        }
        .navigationViewStyle(.stack)
    }
}

// MARK: - 免责声明

struct DisclaimerSheet: View {
    @Environment(\.dismiss) private var dismiss

    private let text = """
    本工具用于在自有车机上安装应用，安装过程需要用户本人确认授权，并承担使用风险。

    一、本工具只做安装包推送与安装，不修改、不破解车机系统，也不提供任何第三方应用的下载与破解服务。

    二、通过本工具安装的应用由用户自行选择，由此引发的兼容问题、功能异常或行车安全风险，由使用者自行承担。

    三、本工具不收集、不上传任何个人信息，诊断日志仅保存在本机，可随时在日志页清除。

    四、本工具为自主实现，界面、配色与素材均为自有，未包含任何第三方应用的设计、代码或素材。
    """

    var body: some View {
        NavigationView {
            ScrollView {
                Text(text)
                    .font(.system(size: 14))
                    .lineSpacing(5)
                    .padding(20)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .navigationTitle("使用须知")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button("完成") { dismiss() }
                }
            }
        }
        .navigationViewStyle(.stack)
    }
}

// MARK: - 弹窗类型

enum AboutSheet: Identifiable {
    case logs
    case disclaimer
    case notes(AppUpdate.Info)

    var id: String {
        switch self {
        case .logs: return "logs"
        case .disclaimer: return "disclaimer"
        case .notes(let info): return "notes-\(info.version)"
        }
    }
}
