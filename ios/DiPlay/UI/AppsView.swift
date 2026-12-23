import SwiftUI

struct AppsView: View {
    @EnvironmentObject private var state: AppState
    @Environment(\.dismiss) private var dismiss

    /// 作为弹窗从「连接」页打开时显示关闭按钮
    var showsCloseButton: Bool = false

    init(showsCloseButton: Bool = false) {
        self.showsCloseButton = showsCloseButton
    }

    @State private var keyword = ""
    @State private var pendingUninstall: CarApps.Item?

    private var filtered: [CarApps.Item] {
        let text = keyword.trimmingCharacters(in: .whitespaces).lowercased()
        guard !text.isEmpty else { return state.apps }
        return state.apps.filter {
            $0.pkg.lowercased().contains(text) || $0.version.lowercased().contains(text)
        }
    }

    var body: some View {
        NavigationView {
            Group {
                if !state.isConnected {
                    emptyState(
                        icon: "wifi.slash",
                        title: "未连接车机",
                        detail: "先在「连接」页连上车机，这里会列出车机上已安装的第三方应用。"
                    )
                } else if state.apps.isEmpty && !state.appsLoading {
                    emptyState(
                        icon: "square.stack.3d.up.slash",
                        title: "没有读到应用",
                        detail: "点右上角刷新，或确认车机 shell 可用。"
                    )
                } else {
                    listView
                }
            }
            .background(Theme.pageBackground.ignoresSafeArea())
            .navigationTitle("车机应用")
            .navigationBarTitleDisplayMode(.large)
            .searchable(text: $keyword, prompt: "搜索包名或版本")
            .toolbar {
                if showsCloseButton {
                    ToolbarItem(placement: .navigationBarLeading) {
                        Button("关闭") { dismiss() }
                    }
                }
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button {
                        Task { await state.loadApps() }
                    } label: {
                        if state.appsLoading {
                            ProgressView()
                        } else {
                            Image(systemName: "arrow.clockwise")
                        }
                    }
                    .disabled(!state.isConnected || state.appsLoading)
                }
            }
        }
        .navigationViewStyle(.stack)
        .alert(item: $pendingUninstall) { item in
            Alert(
                title: Text("卸载 \(item.title)？"),
                message: Text("将从车机上移除 \(item.pkg)，此操作不可撤销。"),
                primaryButton: .destructive(Text("卸载")) {
                    Task { await state.uninstallApp(item) }
                },
                secondaryButton: .cancel(Text("取消"))
            )
        }
    }

    private var listView: some View {
        List {
            Section {
                ForEach(filtered) { item in
                    row(item)
                }
            } header: {
                Text("共 \(filtered.count) 个")
            }
        }
        .listStyle(.insetGrouped)
        .scrollContentBackground(.hidden)
        .refreshable {
            await state.loadApps()
        }
    }

    private func row(_ item: CarApps.Item) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack {
                Text(item.title)
                    .font(.system(size: 15, weight: .semibold))
                Spacer()
                if !item.version.isEmpty {
                    Text("v\(item.version)")
                        .font(.system(size: 11))
                        .foregroundColor(Theme.textSecondary)
                }
            }
            Text(item.pkg)
                .font(.system(size: 12, design: .monospaced))
                .foregroundColor(Theme.textSecondary)
                .lineLimit(1)
                .truncationMode(.middle)
        }
        .padding(.vertical, 3)
        .contentShape(Rectangle())
        .swipeActions(edge: .trailing, allowsFullSwipe: false) {
            Button(role: .destructive) {
                pendingUninstall = item
            } label: {
                Label("卸载", systemImage: "trash")
            }
            Button {
                Task { await state.launchApp(item) }
            } label: {
                Label("启动", systemImage: "play.fill")
            }
            .tint(Theme.accent)
        }
    }

    private func emptyState(icon: String, title: String, detail: String) -> some View {
        VStack(spacing: 12) {
            Image(systemName: icon)
                .font(.system(size: 40, weight: .light))
                .foregroundColor(Theme.textSecondary)
            Text(title)
                .font(.system(size: 16, weight: .semibold))
            Text(detail)
                .font(.system(size: 13))
                .foregroundColor(Theme.textSecondary)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, 40)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}
