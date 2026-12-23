import Foundation

// MARK: - 端到端自检（只在模拟器流水线里用）
//
// CI 把待签 APK 放进 App 沙盒的 Documents/in.apk，用 `--selftest-sign` 启动，
// 这里重签后写出 out.apk 与 selftest.txt，宿主机再把文件取出来用官方 apksigner 验签。
// 正常启动不会进入这个分支。

enum SelfTest {

    static var isRequested: Bool {
        ProcessInfo.processInfo.arguments.contains("--selftest-sign")
    }

    static func runIfRequested() {
        guard isRequested else { return }
        let fm = FileManager.default
        guard let docs = fm.urls(for: .documentDirectory, in: .userDomainMask).first else { return }
        let input = docs.appendingPathComponent("in.apk")
        let output = docs.appendingPathComponent("out.apk")
        let report = docs.appendingPathComponent("selftest.txt")

        var lines: [String] = []
        let start = Date()
        do {
            let data = try Data(contentsOf: input)
            lines.append("输入 \(data.count) 字节")
            // 顺带验证「读已有序列号」
            let existing = ApkSigner.readSerial(of: data) ?? "(读不到)"
            lines.append("原序列号 \(existing)")

            let serial = LaunchArgs.value("serial") ?? "ddb66eefd98476f3"
            let result = try ApkSigner.resign(apk: data, serialHex: serial)
            try result.data.write(to: output)
            lines.append("OK serial=\(result.serialHex)")
            lines.append("entries=\(result.entryCount) stored=\(result.storedCount)")
            lines.append("输出 \(result.data.count) 字节")
            lines.append("耗时 \(String(format: "%.2f", Date().timeIntervalSince(start))) 秒")
        } catch {
            lines.append("FAIL \(error.localizedDescription)")
            lines.append(String(describing: error))
        }
        let text = lines.joined(separator: "\n") + "\n"
        try? text.write(to: report, atomically: true, encoding: .utf8)
        print("[SELFTEST]\n" + text)
    }
}
