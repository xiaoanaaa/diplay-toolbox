import Foundation

/// 车机应用管理：读已安装应用、启动、卸载。
enum CarApps {

    struct Item: Identifiable, Hashable {
        let pkg: String
        var version: String = ""
        var apkPath: String = ""
        var system: Bool = false

        var id: String { pkg }

        var title: String {
            // com.autonavi.amapauto -> amapauto
            let parts = pkg.split(separator: ".")
            return parts.count >= 2 ? String(parts[parts.count - 1]) : pkg
        }
    }

    /// 读取应用列表
    static func list(adb: AdbClient, includeSystem: Bool) async -> [Item] {
        let command = includeSystem ? "pm list packages -f" : "pm list packages -3 -f"
        guard let out = try? await adb.shell(command, timeout: 60) else { return [] }
        if out.contains("未连接") || out.contains("执行异常") { return [] }

        var map: [String: Item] = [:]
        var order: [String] = []

        for raw in out.components(separatedBy: "\n") {
            let line = raw.trimmingCharacters(in: .whitespaces)
            guard line.hasPrefix("package:") else { continue }
            let body = String(line.dropFirst("package:".count))
            var path = ""
            var pkg = body
            if let eq = body.lastIndex(of: "=") {
                path = String(body[body.startIndex..<eq])
                pkg = String(body[body.index(after: eq)...])
            }
            pkg = pkg.trimmingCharacters(in: .whitespaces)
            guard !pkg.isEmpty else { continue }
            if map[pkg] == nil { order.append(pkg) }
            map[pkg] = Item(pkg: pkg, apkPath: path)
        }
        if map.isEmpty { return [] }

        // ★ 必须让车机端先过滤：`dumpsys package packages` 的完整输出有几 MB，
        // 读线程读不完会超时断连（真机日志：安装成功后「读取负载失败」+ 界面卡住）。
        // 只保留解析需要的行，输出能缩到几十 KB。
        if let dump = try? await adb.shell(
            "dumpsys package packages | grep -E 'Package \\[|versionName=|versionCode='",
            timeout: 60
        ) {
            let details = parseDumpsys(dump)
            for pkg in order {
                guard let detail = details[pkg] else { continue }
                if let version = detail.version { map[pkg]?.version = version }
                map[pkg]?.system = detail.system
            }
        }

        return order.compactMap { map[$0] }
    }

    /// 启动应用，返回车机原始输出
    static func launch(adb: AdbClient, pkg: String) async -> String {
        let out = (try? await adb.shell("monkey -p \(pkg) -c android.intent.category.LAUNCHER 1")) ?? ""
        return out.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    static func uninstall(adb: AdbClient, pkg: String) async -> String {
        let out = (try? await adb.shell("pm uninstall \(pkg)", timeout: 60)) ?? ""
        return out.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    // MARK: dumpsys 解析

    private struct Detail {
        var version: String?
        var system: Bool = false
    }

    private static func parseDumpsys(_ dump: String) -> [String: Detail] {
        var out: [String: Detail] = [:]
        var current: String?
        var detail = Detail()

        func flush() {
            if let pkg = current { out[pkg] = detail }
        }

        for line in dump.components(separatedBy: "\n") {
            if let range = line.range(of: "Package [") {
                flush()
                let rest = line[range.upperBound...]
                if let close = rest.firstIndex(of: "]") {
                    current = String(rest[rest.startIndex..<close])
                } else {
                    current = nil
                }
                detail = Detail()
                continue
            }
            guard current != nil else { continue }

            if detail.version == nil, let range = line.range(of: "versionName=") {
                let rest = line[range.upperBound...]
                let value = rest.split(separator: " ").first.map(String.init) ?? ""
                if !value.isEmpty { detail.version = value }
                continue
            }
            if !detail.system, line.contains("pkgFlags=[") || line.contains("flags=[") {
                if line.contains("SYSTEM") { detail.system = true }
            }
        }
        flush()
        return out
    }
}
