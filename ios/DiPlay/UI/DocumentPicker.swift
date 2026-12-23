import SwiftUI
import UniformTypeIdentifiers

/// UIKit 版文档选择器（拷贝模式）。
///
/// 为什么不用 SwiftUI 的 `.fileImporter`：
/// 1. `.fileImporter` 走的是 in-place 打开路径，App 若没有声明 `CFBundleDocumentTypes`，
///    真机（iOS 18）上选中文件会**卡在选择器里不返回**——本项目的现场故障就是这个。
/// 2. `.fileImporter` 没法指定 `asCopy`，只能拿到 security-scoped URL；
///    拷贝模式下系统把文件复制进沙盒，拿到的 URL 直接可读，最稳。
/// 3. `.fileImporter` 与 `.sheet` 挂在同一个视图上时，SwiftUI 的呈现上下文会互相抢占，
///    选取器弹得出、结果回不来。统一由 RootView 用一个 sheet 入口呈现，本组件只负责弹选取器。
struct DocumentPicker: UIViewControllerRepresentable {
    var onPick: (Result<[URL], Error>) -> Void
    var onCancel: () -> Void = {}

    func makeCoordinator() -> Coordinator {
        Coordinator(onPick: onPick, onCancel: onCancel)
    }

    func makeUIViewController(context: Context) -> UIViewController {
        // 选取器是 modal 型控制器，不能直接作为 child，用一个空控制器做锚点来 present
        let anchor = UIViewController()
        DispatchQueue.main.async {
            let picker = UIDocumentPickerViewController(forOpeningContentTypes: [.data], asCopy: true)
            picker.allowsMultipleSelection = false
            picker.delegate = context.coordinator
            anchor.present(picker, animated: true)
        }
        return anchor
    }

    func updateUIViewController(_ uiViewController: UIViewController, context: Context) {}

    final class Coordinator: NSObject, UIDocumentPickerDelegate {
        let onPick: (Result<[URL], Error>) -> Void
        let onCancel: () -> Void

        init(onPick: @escaping (Result<[URL], Error>) -> Void, onCancel: @escaping () -> Void) {
            self.onPick = onPick
            self.onCancel = onCancel
        }

        func documentPicker(_ controller: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
            onPick(.success(urls))
        }

        func documentPickerWasCancelled(_ controller: UIDocumentPickerViewController) {
            onCancel()
        }
    }
}
