import SwiftUI

enum Theme {
    static let accent = Color(red: 0.16, green: 0.40, blue: 1.0)
    static let ok = Color(red: 0.13, green: 0.70, blue: 0.40)
    static let warn = Color(red: 0.96, green: 0.62, blue: 0.10)
    static let danger = Color(red: 0.92, green: 0.26, blue: 0.26)

    static let card = Color(uiColor: .secondarySystemGroupedBackground)
    static let pageBackground = Color(uiColor: .systemGroupedBackground)
    static let fill = Color(uiColor: .tertiarySystemFill)
    static let textSecondary = Color(uiColor: .secondaryLabel)
}

// MARK: - 卡片

struct Card<Content: View>: View {
    private let content: Content

    init(@ViewBuilder content: () -> Content) {
        self.content = content()
    }

    var body: some View {
        content
            .padding(16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.card)
            .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
    }
}

// MARK: - 按钮

struct PrimaryButtonStyle: ButtonStyle {
    var enabled: Bool = true

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 16, weight: .semibold))
            .foregroundColor(.white)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 14)
            .background(enabled ? Theme.accent : Theme.accent.opacity(0.35))
            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
            .opacity(configuration.isPressed ? 0.82 : 1.0)
    }
}

struct SecondaryButtonStyle: ButtonStyle {
    var enabled: Bool = true

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 15, weight: .medium))
            .foregroundColor(enabled ? Theme.accent : Theme.textSecondary)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 12)
            .background(Theme.fill)
            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
            .opacity(configuration.isPressed ? 0.7 : 1.0)
    }
}

// MARK: - 标签

struct StatusPill: View {
    let text: String
    let color: Color

    var body: some View {
        HStack(spacing: 5) {
            Circle()
                .fill(color)
                .frame(width: 6, height: 6)
            Text(text)
                .font(.system(size: 12, weight: .medium))
                .foregroundColor(color)
        }
        .padding(.horizontal, 9)
        .padding(.vertical, 4)
        .background(color.opacity(0.12))
        .clipShape(Capsule())
    }
}

struct KeyValueRow: View {
    let key: String
    let value: String
    var mono: Bool = false

    var body: some View {
        HStack(alignment: .top) {
            Text(key)
                .font(.system(size: 14))
                .foregroundColor(Theme.textSecondary)
            Spacer(minLength: 12)
            Text(value)
                .font(mono ? .system(size: 13, design: .monospaced) : .system(size: 14, weight: .medium))
                .foregroundColor(.primary)
                .multilineTextAlignment(.trailing)
        }
    }
}

struct SectionTitle: View {
    let text: String

    var body: some View {
        Text(text)
            .font(.system(size: 13, weight: .semibold))
            .foregroundColor(Theme.textSecondary)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 4)
    }
}

// MARK: - 忙碌浮层

struct BusyOverlay: View {
    let text: String
    let progress: Double
    /// 点了就收起浮层（车机不回命令时用户能自救）
    var onCancel: (() -> Void)? = nil

    var body: some View {
        ZStack {
            Color.black.opacity(0.18).ignoresSafeArea()
            VStack(spacing: 14) {
                if progress > 0 {
                    ProgressView(value: min(max(progress, 0), 1))
                        .progressViewStyle(.linear)
                        .frame(width: 190)
                } else {
                    ProgressView()
                }
                Text(text)
                    .font(.system(size: 14, weight: .medium))
                    .multilineTextAlignment(.center)
                if let onCancel = onCancel {
                    Button("取消等待", action: onCancel)
                        .font(.system(size: 13, weight: .medium))
                        .foregroundColor(Theme.accent)
                }
            }
            .padding(22)
            .frame(minWidth: 220)
            .background(.regularMaterial)
            .clipShape(RoundedRectangle(cornerRadius: 18, style: .continuous))
        }
        .transition(.opacity)
    }
}

// MARK: - 平台胶囊选择器（云端 / 商店两页共用）

struct PlatformChips: View {
    @EnvironmentObject private var state: AppState

    var body: some View {
        // 五个平台名字长短差别很大（梧桐 / CS55PLUS蓝鲸版），分段控件会挤成省略号
        ScrollViewReader { proxy in
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(CarPlatform.all) { platform in
                        let selected = state.platform.id == platform.id
                        Button {
                            state.platform = platform
                        } label: {
                            Text(platform.name)
                                .font(.system(size: 13, weight: selected ? .semibold : .regular))
                                .lineLimit(1)
                                .padding(.horizontal, 14)
                                .padding(.vertical, 8)
                                .foregroundColor(selected ? .white : .primary)
                                .background(selected ? Theme.accent : Theme.fill)
                                .clipShape(Capsule())
                        }
                        .buttonStyle(.plain)
                        .id(platform.id)
                    }
                }
                .padding(.vertical, 2)
            }
            .onAppear { center(proxy) }
            .onChange(of: state.platform.id) { _ in center(proxy) }
        }
    }

    /// 选中项（尤其第 5 个平台）可能在横滑区域外，滚到中间让用户看得见
    private func center(_ proxy: ScrollViewProxy) {
        let id = state.platform.id
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) {
            withAnimation(.easeInOut(duration: 0.2)) {
                proxy.scrollTo(id, anchor: .center)
            }
        }
    }
}

// MARK: - 平台卡片

struct PlatformCard: View {
    @EnvironmentObject private var state: AppState

    var body: some View {
        Card {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text("车机平台")
                        .font(.system(size: 14, weight: .semibold))
                    Spacer()
                    Text("清单：\(state.manifestSource) · \(state.manifest?.files.count ?? 0) 项")
                        .font(.system(size: 12))
                        .foregroundColor(Theme.textSecondary)
                }

                PlatformChips()

                Text(state.platform.models)
                    .font(.system(size: 12))
                    .foregroundColor(Theme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}
