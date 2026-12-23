import Foundation
import UIKit

/// 环境完整性检测（纵深防御，与安卓版 Integrity.guard 同级）。
/// 只挡脚本小子：越狱设备改包绕过本地授权的成本很低。
/// 真正的底线是服务端 Worker 对资产的 X-License-Key 鉴权，本检测不是致命缺口。
enum Integrity {
    static func guardOK() -> Bool {
        // 越狱常见特征
        let paths = ["/Applications/Cydia.app", "/usr/sbin/sshd",
                     "/etc/apt", "/private/var/lib/apt", "/bin/bash"]
        if paths.contains(where: { FileManager.default.fileExists(atPath: $0) }) { return false }
        if let url = URL(string: "cydia://package/com.example"),
           UIApplication.shared.canOpenURL(url) { return false }
        // 沙盒完整性：越狱后可写沙盒外
        let probe = "/private/diplay_integrity_" + UUID().uuidString
        do {
            try "x".write(toFile: probe, atomically: true, encoding: .utf8)
            try? FileManager.default.removeItem(atPath: probe)
            return false  // 能写沙盒外 = 越狱
        } catch {
            return true
        }
    }
}
