import SwiftUI

struct ConsoleView: View {
    @EnvironmentObject private var state: AppState

    @State private var command = ""
    @State private var output: [String] = []
    @State private var running = false

    private struct QuickCommand: Identifiable {
        let id: String
        let command: String
    }

    private let quickCommands: [QuickCommand] = [
        QuickCommand(id: "设备型号", command: "getprop ro.product.model"),
        QuickCommand(id: "车机 IP", command: "ip -f inet addr show wlan0"),
        QuickCommand(id: "三方应用", command: "pm list packages -3"),
        QuickCommand(id: "开启无线调试", command: "setprop service.adb.tcp.port 5555")
    ]

    var body: some View {
        NavigationView {
            VStack(spacing: 0) {
                terminal
                Divider()
                quickBar
                inputBar
            }
            .background(Theme.pageBackground.ignoresSafeArea())
            .navigationTitle("终端")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button("清空") {
                        output.removeAll()
                    }
                    .disabled(output.isEmpty)
                }
            }
        }
        .navigationViewStyle(.stack)
    }

    // MARK: 输出

    private var terminal: some View {
        ScrollViewReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: 3) {
                    if output.isEmpty {
                        Text(state.isConnected
                             ? "已连接 \(state.deviceName)。输入命令后点发送，或直接用下方快捷命令。"
                             : "未连接车机。终端命令需要先连上车机。")
                            .font(.system(size: 12, design: .monospaced))
                            .foregroundColor(Theme.textSecondary)
                            .padding(.top, 8)
                    }
                    ForEach(output.indices, id: \.self) { index in
                        Text(output[index])
                            .font(.system(size: 12, design: .monospaced))
                            .foregroundColor(output[index].hasPrefix("$") ? Theme.accent : .primary)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .textSelection(.enabled)
                    }
                    Color.clear.frame(height: 1).id("bottom")
                }
                .padding(14)
            }
            .onChange(of: output.count) { _ in
                withAnimation(.easeOut(duration: 0.15)) {
                    proxy.scrollTo("bottom", anchor: .bottom)
                }
            }
        }
    }

    // MARK: 快捷命令

    private var quickBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(quickCommands) { item in
                    Button {
                        Task { await run(item.command) }
                    } label: {
                        Text(item.id)
                            .font(.system(size: 12, weight: .medium))
                            .foregroundColor(state.isConnected ? Theme.accent : Theme.textSecondary)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 7)
                            .background(Theme.fill)
                            .clipShape(Capsule())
                    }
                    .disabled(!state.isConnected || running)
                }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 9)
        }
    }

    // MARK: 输入

    private var inputBar: some View {
        HStack(spacing: 10) {
            TextField("输入 shell 命令", text: $command)
                .font(.system(size: 14, design: .monospaced))
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .padding(.horizontal, 12)
                .padding(.vertical, 10)
                .background(Theme.fill)
                .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                .onSubmit {
                    Task { await run(command) }
                }

            Button {
                Task { await run(command) }
            } label: {
                if running {
                    ProgressView()
                        .frame(width: 52, height: 38)
                } else {
                    Text("发送")
                        .font(.system(size: 14, weight: .semibold))
                        .foregroundColor(.white)
                        .frame(width: 52, height: 38)
                        .background(state.isConnected ? Theme.accent : Theme.accent.opacity(0.35))
                        .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                }
            }
            .disabled(!state.isConnected || running)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 10)
        .background(Theme.card)
    }

    private func run(_ text: String) async {
        let cmd = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cmd.isEmpty, state.isConnected, !running else { return }
        running = true
        output.append("$ " + cmd)
        command = ""
        defer { running = false }

        do {
            let result = try await state.adb.shell(cmd, timeout: 40)
            output.append(result.isEmpty ? "（无输出）" : result)
        } catch {
            let message = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            output.append("错误：" + message)
        }
    }
}
