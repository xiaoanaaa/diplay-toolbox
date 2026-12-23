import Foundation

/// 局域网 ADB 设备搜索：扫本机所在网段，找开着 ADB 端口的车机。
///
/// 只做 TCP 端口探测，不碰车机数据；拿到候选后再读一次车机 banner 认出型号。
///
/// 1.5.4 起对齐安卓端 WifiDiscovery：
///   - 收集本机**全部**局域网 IPv4（iOS 上 Wi-Fi 是 en0、个人热点是 ap1、
///     对等网络是 bridge100）。手机同时开 Wi-Fi 和热点时只有一个地址的话，
///     会漏掉另一个网段上的车机。
///   - 同时试常见无线调试端口，不只 5555。
///   - 取不到本机地址时，改扫常见热点网段兜底。
enum WifiDiscovery {

    struct Hit: Identifiable {
        let ip: String
        let port: Int
        var model: String = ""

        var id: String { "\(ip):\(port)" }

        var title: String {
            model.isEmpty ? ip : model
        }
    }

    enum ScanError: LocalizedError {
        case noNetwork
        var errorDescription: String? {
            switch self {
            case .noNetwork: return "没有取到本机 WiFi 地址，请确认已连上车机热点"
            }
        }
    }

    /// 常见无线调试端口：车机可能用 5555，也可能用 5554/5556/5557 或 5037
    static let commonPorts: [Int] = [5555, 5554, 5556, 5557, 5037]

    /// 拿不到本机地址时的兜底网段：安卓热点 / iPhone 热点 / Windows 热点
    static let fallbackPrefixes: [String] = [
        "192.168.43", "192.168.42", "172.20.10", "192.168.137",
    ]

    // MARK: 本机地址

    /// 本机所有局域网 IPv4 地址
    ///
    /// iOS 的热点接口是 ap1，对等网络是 bridge100，都可能连着车机，
    /// 所以这里不只取第一个地址。
    static func localIPv4All() -> [String] {
        var out: [String] = []
        var addrs: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&addrs) == 0, let first = addrs else { return out }
        defer { freeifaddrs(addrs) }

        var pointer: UnsafeMutablePointer<ifaddrs>? = first
        while let current = pointer {
            let flags = Int32(current.pointee.ifa_flags)
            if let addr = current.pointee.ifa_addr {
                let family = addr.pointee.sa_family
                if family == UInt8(AF_INET) && (flags & IFF_UP) != 0 && (flags & IFF_LOOPBACK) == 0 {
                    let name = String(cString: current.pointee.ifa_name)
                    if isLANInterface(name) {
                        var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))
                        if getnameinfo(addr, socklen_t(addr.pointee.sa_len),
                                       &host, socklen_t(host.count),
                                       nil, 0, NI_NUMERICHOST) == 0 {
                            let ip = String(cString: host)
                            if usable(ip) && !out.contains(ip) {
                                out.append(ip)
                            }
                        }
                    }
                }
            }
            pointer = current.pointee.ifa_next
        }
        return out
    }

    /// 兼容旧调用：取第一个局域网地址
    static func localIPv4() -> String? {
        return localIPv4All().first
    }

    /// 扫描用的网段（前三位）；一个都取不到时用热点网段兜底
    static func localSubnets() -> [String] {
        var out: [String] = []
        for ip in localIPv4All() {
            let p = prefix3(ip)
            if !p.isEmpty && !out.contains(p) { out.append(p) }
        }
        return out.isEmpty ? fallbackPrefixes : out
    }

    /// 兼容旧调用：单个网段
    static var localSubnet: String? {
        return localSubnets().first
    }

    /// 只有局域网接口才算：Wi-Fi(en)、个人热点(ap)、对等网络(bridge/p2p)
    private static func isLANInterface(_ name: String) -> Bool {
        let n = name.lowercased()
        if n.hasPrefix("en") || n.hasPrefix("ap") || n.hasPrefix("bridge")
            || n.hasPrefix("p2p") || n.hasPrefix("awdl") {
            return true
        }
        // utun 是 VPN 隧道、anpi 是苹果私有接口，扫了也没意义
        return false
    }

    /// 排除 0.x / 127.x / 169.254.x 这类不能当扫描基准的地址
    private static func usable(_ ip: String) -> Bool {
        return !ip.isEmpty
            && !ip.hasPrefix("0.")
            && !ip.hasPrefix("127.")
            && !ip.hasPrefix("169.254.")
    }

    /// 取 IPv4 前三段，形如 192.168.43
    private static func prefix3(_ ipv4: String) -> String {
        let parts = ipv4.split(separator: ".")
        guard parts.count == 4 else { return "" }
        return "\(parts[0]).\(parts[1]).\(parts[2])"
    }

    // MARK: 扫描

    /// 扫描局域网里开放常见 ADB 端口的地址
    ///
    /// 先扫 5555（绝大多数车机用它），扫不到再试其余端口，
    /// 免得每次都跑满 5 个端口拖慢等待。
    static func scan(ports: [Int] = commonPorts,
                     timeout: TimeInterval = 0.6,
                     concurrency: Int = 64) async -> [Hit] {
        let subnets = localSubnets()
        let usePorts = ports.isEmpty ? [5555] : ports

        var hits = await scan(subnets: subnets, ports: [5555], timeout: timeout, concurrency: concurrency)
        if hits.isEmpty {
            let rest = usePorts.filter { $0 != 5555 }
            if !rest.isEmpty {
                hits = await scan(subnets: subnets, ports: rest, timeout: timeout, concurrency: concurrency)
            }
        }
        return hits
    }

    /// 兼容旧调用：只扫一个端口
    static func scan(port: Int,
                     timeout: TimeInterval = 0.6,
                     concurrency: Int = 64) async -> [Hit] {
        return await scan(ports: [port], timeout: timeout, concurrency: concurrency)
    }

    /// 扫多个网段 × 多个端口
    private static func scan(subnets: [String],
                             ports: [Int],
                             timeout: TimeInterval,
                             concurrency: Int) async -> [Hit] {
        return await withCheckedContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                var hits: [Hit] = []
                let hitsLock = NSLock()
                let group = DispatchGroup()
                let semaphore = DispatchSemaphore(value: max(1, concurrency))

                for subnet in subnets {
                    for port in ports {
                        for i in 1...254 {
                            semaphore.wait()
                            group.enter()
                            let ip = "\(subnet).\(i)"
                            DispatchQueue.global(qos: .utility).async {
                                defer {
                                    semaphore.signal()
                                    group.leave()
                                }
                                if isPortOpen(ip: ip, port: port, timeout: timeout) {
                                    hitsLock.lock()
                                    hits.append(Hit(ip: ip, port: port))
                                    hitsLock.unlock()
                                }
                            }
                        }
                    }
                }

                group.wait()
                let sorted = hits.sorted {
                    let c = compareIP($0.ip, $1.ip)
                    return c != 0 ? c < 0 : $0.port < $1.port
                }
                continuation.resume(returning: sorted)
            }
        }
    }

    private static func isPortOpen(ip: String, port: Int, timeout: TimeInterval) -> Bool {
        let socket = AdbSocket()
        do {
            try socket.connect(host: ip, port: UInt16(port), timeout: timeout)
            socket.close()
            return true
        } catch {
            socket.close()
            return false
        }
    }

    private static func compareIP(_ a: String, _ b: String) -> Int {
        let pa = a.split(separator: ".").compactMap { Int($0) }
        let pb = b.split(separator: ".").compactMap { Int($0) }
        for i in 0..<min(pa.count, pb.count) {
            if pa[i] != pb[i] { return pa[i] - pb[i] }
        }
        return 0
    }

    // MARK: 探测型号

    /// 连上后只发 CNXN、不回传公钥，车机上不会弹窗；未授权时返回空串
    static func probe(ip: String, port: Int, timeout: TimeInterval = 2.0) async -> String {
        await withCheckedContinuation { continuation in
            DispatchQueue.global(qos: .utility).async {
                continuation.resume(returning: probeBlocking(ip: ip, port: port, timeout: timeout))
            }
        }
    }

    private static func probeBlocking(ip: String, port: Int, timeout: TimeInterval) -> String {
        let socket = AdbSocket()
        defer { socket.close() }
        do {
            try socket.connect(host: ip, port: UInt16(port), timeout: timeout)

            var banner = Array("host::features=shell_v2,cmd".utf8)
            banner.append(0)
            var frame = LE.u32(0x4E584E43)
            frame.append(contentsOf: LE.u32(0x01000000))
            frame.append(contentsOf: LE.u32(4096))
            frame.append(contentsOf: LE.u32(UInt32(banner.count)))
            frame.append(contentsOf: LE.u32(banner.reduce(UInt32(0)) { $0 &+ UInt32($1) }))
            frame.append(contentsOf: LE.u32(0x4E584E43 ^ 0xFFFF_FFFF))
            frame.append(contentsOf: banner)
            try socket.writeAll(frame)

            let header = try socket.readExact(24, timeout: timeout)
            let cmd = LE.readU32(header, 0)
            let dLen = LE.readU32(header, 12)
            guard cmd == 0x4E584E43 else { return "" }
            let data = dLen > 0 ? try socket.readExact(Int(dLen), timeout: timeout) : []
            return AdbClient.parseBanner(data)
        } catch {
            return ""
        }
    }
}
