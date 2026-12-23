import SwiftUI

/// AppState 是 @MainActor，这里整体标注以保证 @StateObject 的初始化器在主线程上下文
@MainActor
struct RootView: View {
    @StateObject private var state = AppState()

    var body: some View {
        ZStack {
            TabView(selection: $state.selectedTab) {
                HomeView()
                    .tabItem { Label("连接", systemImage: "bolt.horizontal.circle") }
                    .tag(0)

                ConsoleView()
                    .tabItem { Label("终端", systemImage: "terminal") }
                    .tag(1)

                AboutView()
                    .tabItem { Label("我的", systemImage: "person.crop.circle") }
                    .tag(2)
            }
            .tint(Theme.accent)

            // 全 App 唯一的弹窗呈现点：多个 sheet / fileImporter 挂同一视图会互相抢呈现上下文
            .sheet(item: $state.sheet) { sheet in
                switch sheet {
                case .importer:
                    DocumentPicker(
                        onPick: { result in
                            state.sheet = nil
                            switch result {
                            case .success(let urls):
                                guard let url = urls.first else { return }
                                Task { await state.installLocalApk(url: url) }
                            case .failure(let error):
                                state.append("选择文件失败：\(error.localizedDescription)")
                                state.showToast("无法读取所选文件")
                            }
                        },
                        onCancel: {
                            state.sheet = nil
                        }
                    )
                    .ignoresSafeArea()
                case .apps:
                    AppsView(showsCloseButton: true)
                }
            }

            if let busy = state.busyText {
                BusyOverlay(text: busy, progress: state.progress) {
                    state.cancelBusy()
                }
                .zIndex(2)
            }

            if let toast = state.toast {
                VStack {
                    Spacer()
                    Text(toast)
                        .font(.system(size: 14, weight: .medium))
                        .foregroundColor(.white)
                        .padding(.horizontal, 18)
                        .padding(.vertical, 11)
                        .background(Color.black.opacity(0.78))
                        .clipShape(Capsule())
                        .padding(.bottom, 72)
                }
                .transition(.opacity)
                .zIndex(3)
                .allowsHitTesting(false)
            }
        }
        .environmentObject(state)
    }
}
