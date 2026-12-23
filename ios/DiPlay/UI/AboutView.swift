import SwiftUI
import UIKit

struct AboutView: View {
    @EnvironmentObject private var state: AppState

    /// 弹窗统一入口：同一视图挂多个 .sheet 会互相抢呈现上下文（只留最后一个能弹）
    @State private var sheet: AboutSheet?


    private var appVersion: String {
        let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "1.0"
        let build = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "1"
        return "\(version) (\(build))"
    }

    var body: some View {
        NavigationView {
            ScrollView {
                VStack(spacing: 14) {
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

    var id: String {
        switch self {
        case .logs: return "logs"
        case .disclaimer: return "disclaimer"
        }
    }
}
