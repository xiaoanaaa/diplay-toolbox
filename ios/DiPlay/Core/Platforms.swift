import Foundation

/// 启动参数读取：兼容 `--key=value` 与 `-key=value`
/// （`xcrun simctl launch` 传参时前缀可能被吞成单横线，两种都认）
enum LaunchArgs {
    static func value(_ key: String) -> String? {
        for arg in ProcessInfo.processInfo.arguments {
            for prefix in ["--\(key)=", "-\(key)="] where arg.hasPrefix(prefix) {
                return String(arg.dropFirst(prefix.count))
            }
        }
        return nil
    }
}

/// 车机平台：安装包文件名前缀与适用车型。
///
/// 平台表与手机版工具箱 `Platform.java`、PC 端《三平台签名.py》保持一致（当前 5 个）。
/// 名字叫「三平台签名」是历史叫法，实际早已扩到 5 个：同证书规则、仅序列号不同。
struct CarPlatform: Identifiable, Hashable {
    let id: String
    let name: String
    let prefix: String
    let serial: String
    let models: String

    /// 顺序即选择器顺序；新增平台追加在末尾，避免老索引错位
    static let all: [CarPlatform] = [
        CarPlatform(id: "wt", name: "梧桐", prefix: "wt", serial: "ddb66eefd98476f3",
                    models: "2021-2022 款 UNI-T、二代 / 三代 CS75PLUS、CS55PLUS、23 款 CS85"),
        CarPlatform(id: "fy", name: "飞鱼", prefix: "fy", serial: "d42599c0446bdafc",
                    models: "UNI-K、UNI-V、二代 / 三代 CS55PLUS、锐程PLUS、锐程CC、22-25 款逸动PLUS、22-23 款 CS75 蓝鲸版、22-23 款 CS35PLUS、逸达、启源 A05 / A06 / Q05、二代 UNI-T"),
        CarPlatform(id: "cs75p", name: "一代CS75P", prefix: "cs75p", serial: "91ee0710f45b5e2e",
                    models: "仅一代 CS75PLUS"),
        CarPlatform(id: "unit", name: "UNI-T基础款", prefix: "unit", serial: "adf2a6e17d73b1e4",
                    models: "仅 2020 款 UNI-T 及之前款型"),
        CarPlatform(id: "55p", name: "CS55PLUS蓝鲸版", prefix: "55p", serial: "9eb35d3cdd129f1c",
                    models: "仅 CS55PLUS 蓝鲸版")
    ]

    static func byId(_ id: String) -> CarPlatform {
        return all.first { $0.id == id } ?? all[0]
    }

    /// 安装包文件名是否属于本平台（形如 wt-DiPlayStore.apk）
    func matches(fileName: String) -> Bool {
        return fileName.hasPrefix(prefix + "-")
    }
}
