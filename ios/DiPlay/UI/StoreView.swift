import SwiftUI

/// 商店：DiPlay 商店安装包的下载与安装。
/// 安装包取自同一份云端清单（{平台}-DiPlayStore.apk），不需要授权，连上就能装。
struct StoreView: View {
    @EnvironmentObject private var state: AppState

    /// 车机上是否已经装了 DiPlay 商店
    private var installed: CarApps.Item? {
        state.apps.first { $0.pkg == ManifestFile.storePackageName }
    }

    var body: some View {
        NavigationView {
            ScrollView {
                VStack(spacing: 14) {
                    PlatformCard()
                    if let error = state.manifestError {
                        warningCard(error)
                    }
                    storeCard
                    tipCard
                }
                .padding(16)
                .padding(.bottom, 24)
            }
            .background(Theme.pageBackground.ignoresSafeArea())
            .navigationTitle("商店")
            .navigationBarTitleDisplayMode(.large)
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button {
                        Task {
                            await state.refreshManifest()
                            await state.loadApps()
                        }
                    } label: {
                        Image(systemName: "arrow.clockwise")
                    }
                    .disabled(state.isBusy)
                }
            }
        }
        .navigationViewStyle(.stack)
    }

    // MARK: 商店卡

    @ViewBuilder
    private var storeCard: some View {
        if let file = state.storeFile {
            Card {
                VStack(alignment: .leading, spacing: 16) {
                    HStack(spacing: 14) {
                        ZStack {
                            RoundedRectangle(cornerRadius: 16, style: .continuous)
                                .fill(Theme.accent.opacity(0.12))
                                .frame(width: 60, height: 60)
                            Image(systemName: "bag.fill")
                                .font(.system(size: 26, weight: .medium))
                                .foregroundColor(Theme.accent)
                        }

                        VStack(alignment: .leading, spacing: 4) {
                            Text(file.displayName)
                                .font(.system(size: 18, weight: .bold))
                                .lineLimit(1)
                            HStack(spacing: 6) {
                                if !file.version.isEmpty {
                                    Text("v\(file.version)")
                                }
                                Text(state.formatSize(file.size))
                            }
                            .font(.system(size: 12))
                            .foregroundColor(Theme.textSecondary)
                            Text(file.pkg)
                                .font(.system(size: 11, design: .monospaced))
                                .foregroundColor(Theme.textSecondary)
                        }
                        Spacer(minLength: 0)
                    }

                    if !file.summary.isEmpty {
                        Text(file.summary)
                            .font(.system(size: 13))
                            .foregroundColor(Theme.textSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }

                    if let item = installed {
                        HStack(spacing: 6) {
                            Image(systemName: "checkmark.circle.fill")
                                .foregroundColor(Theme.ok)
                            Text("车机已安装\(item.version.isEmpty ? "" : " v\(item.version)")，可直接覆盖安装新版本")
                                .font(.system(size: 12))
                                .foregroundColor(Theme.textSecondary)
                        }
                    }

                    Button {
                        Task { await state.installStore() }
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: "arrow.down.circle")
                            Text(installTitle)
                        }
                    }
                    .buttonStyle(PrimaryButtonStyle(enabled: canInstall))
                    .disabled(!canInstall)

                    if !state.isConnected {
                        Text("先到「连接」页连上车机，再回来安装。")
                            .font(.system(size: 12))
                            .foregroundColor(Theme.warn)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        } else {
            Card {
                VStack(spacing: 10) {
                    Image(systemName: "bag.badge.questionmark")
                        .font(.system(size: 34, weight: .light))
                        .foregroundColor(Theme.textSecondary)
                    Text("清单里没有这个平台的商店安装包")
                        .font(.system(size: 14, weight: .semibold))
                    Text("换一个平台，或点右上角刷新云端清单。")
                        .font(.system(size: 12))
                        .foregroundColor(Theme.textSecondary)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 16)
            }
        }
    }

    private var canInstall: Bool {
        state.isConnected && !state.isBusy && state.storeFile != nil
    }

    private var installTitle: String {
        if !state.isConnected { return "先连接车机" }
        return installed == nil ? "安装到车机" : "覆盖安装"
    }

    // MARK: 说明

    private var tipCard: some View {
        Card {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 6) {
                    Image(systemName: "info.circle")
                        .foregroundColor(Theme.accent)
                    Text("说明")
                        .font(.system(size: 14, weight: .semibold))
                }
                Text("• 商店安装包取自云端清单，直接下载安装，不需要授权\n• 装好后可在车机上打开 DiPlay 商店安装应用\n• 云端 APP 在「云端」页，需要授权后才能安装")
                    .font(.system(size: 13))
                    .foregroundColor(Theme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private func warningCard(_ text: String) -> some View {
        HStack(spacing: 8) {
            Image(systemName: "exclamationmark.triangle")
                .foregroundColor(Theme.warn)
            Text(text)
                .font(.system(size: 12))
                .foregroundColor(Theme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.warn.opacity(0.10))
        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
    }
}
