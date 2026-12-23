import SwiftUI

/// 云端 APP：清单里除 DiPlay 商店安装包以外的应用。
/// 安装需要授权，未授权时按钮变灰并拦住安装。
struct CloudView: View {
    @EnvironmentObject private var state: AppState

    var body: some View {
        NavigationView {
            ScrollView {
                VStack(spacing: 14) {
                    PlatformCard()
                    licenseCard
                    if let error = state.manifestError {
                        warningCard(error)
                    }
                    listCard
                }
                .padding(16)
                .padding(.bottom, 24)
            }
            .background(Theme.pageBackground.ignoresSafeArea())
            .navigationTitle("云端 APP")
            .navigationBarTitleDisplayMode(.large)
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button {
                        Task { await state.refreshManifest() }
                    } label: {
                        Image(systemName: "arrow.clockwise")
                    }
                    .disabled(state.isBusy)
                }
            }
        }
        .navigationViewStyle(.stack)
    }

    // MARK: 授权状态

    @ViewBuilder
    private var licenseCard: some View {
        if state.isLicensed {
            HStack(spacing: 8) {
                Image(systemName: "checkmark.seal.fill")
                    .foregroundColor(Theme.ok)
                Text("已授权 · \(state.licenseStatus)")
                    .font(.system(size: 13, weight: .medium))
                Spacer()
                Text("可安装全部云端 APP")
                    .font(.system(size: 12))
                    .foregroundColor(Theme.textSecondary)
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.ok.opacity(0.10))
            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        } else {
            HStack(spacing: 10) {
                Image(systemName: "lock.fill")
                    .foregroundColor(Theme.warn)
                VStack(alignment: .leading, spacing: 3) {
                    Text("云端 APP 需要授权后才能安装")
                        .font(.system(size: 13, weight: .semibold))
                    Text("到「我的」页输入授权码激活，本机状态：\(state.licenseStatus)")
                        .font(.system(size: 12))
                        .foregroundColor(Theme.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 6)
                Button {
                    state.goActivate()
                } label: {
                    Text("去激活")
                        .font(.system(size: 13, weight: .semibold))
                        .foregroundColor(.white)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 7)
                        .background(Theme.accent)
                        .clipShape(Capsule())
                }
                .buttonStyle(.plain)
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.warn.opacity(0.10))
            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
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

    // MARK: 应用列表

    private var listCard: some View {
        Card {
            VStack(spacing: 0) {
                HStack {
                    Text("可安装应用")
                        .font(.system(size: 14, weight: .semibold))
                    Spacer()
                    Text("\(state.cloudFiles.count) 个")
                        .font(.system(size: 12))
                        .foregroundColor(Theme.textSecondary)
                }
                .padding(.bottom, 10)

                if state.cloudFiles.isEmpty {
                    Text(state.manifest == nil ? "清单尚未加载" : "该平台暂无可安装应用")
                        .font(.system(size: 13))
                        .foregroundColor(Theme.textSecondary)
                        .frame(maxWidth: .infinity, alignment: .center)
                        .padding(.vertical, 26)
                } else {
                    ForEach(state.cloudFiles, id: \.name) { file in
                        row(file)
                        if file.name != state.cloudFiles.last?.name {
                            Divider()
                        }
                    }
                }
            }
        }
    }

    private func row(_ file: ManifestFile) -> some View {
        let enabled = state.isConnected && !state.isBusy && state.isLicensed
        return HStack(alignment: .center, spacing: 12) {
            ZStack {
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .fill(Theme.accent.opacity(0.10))
                    .frame(width: 40, height: 40)
                Image(systemName: icon(for: file))
                    .font(.system(size: 17, weight: .medium))
                    .foregroundColor(Theme.accent)
            }

            VStack(alignment: .leading, spacing: 3) {
                Text(file.displayName)
                    .font(.system(size: 15, weight: .medium))
                    .lineLimit(1)
                HStack(spacing: 6) {
                    if !file.version.isEmpty {
                        Text("v\(file.version)")
                    }
                    Text(state.formatSize(file.size))
                    if !file.pkg.isEmpty {
                        Text(file.pkg)
                            .lineLimit(1)
                            .truncationMode(.middle)
                    }
                }
                .font(.system(size: 11))
                .foregroundColor(Theme.textSecondary)
            }

            Spacer(minLength: 6)

            Button {
                Task { await state.installCloudFile(file) }
            } label: {
                Text(state.isLicensed ? "安装" : "需授权")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundColor(enabled ? .white : Theme.textSecondary)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 7)
                    .background(enabled ? Theme.accent : Theme.fill)
                    .clipShape(Capsule())
            }
            .disabled(!state.isConnected || state.isBusy)
        }
        .padding(.vertical, 9)
    }

    private func icon(for file: ManifestFile) -> String {
        let lower = (file.displayName + file.name).lowercased()
        if lower.contains("地图") || lower.contains("map") { return "map" }
        if lower.contains("音乐") || lower.contains("music") || lower.contains("qq") { return "music.note" }
        if lower.contains("视频") || lower.contains("video") { return "play.rectangle" }
        if lower.contains("carlife") || lower.contains("carlink") || lower.contains("互联") { return "car.side" }
        if lower.contains("浏览器") || lower.contains("via") { return "safari" }
        if lower.contains("桌面") { return "rectangle.3.group" }
        if lower.contains("悬浮") { return "circle.dotted" }
        if lower.contains("hook") || lower.contains("卸载") { return "wrench.and.screwdriver" }
        return "shippingbox"
    }
}
