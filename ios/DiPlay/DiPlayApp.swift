import SwiftUI

@main
struct DiPlayApp: App {

    init() {
        // 模拟器流水线的端到端自检入口（正常启动什么都不做）
        SelfTest.runIfRequested()
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .preferredColorScheme(nil)
        }
    }
}
