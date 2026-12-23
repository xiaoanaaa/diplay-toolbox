import Foundation
import CryptoKit

/// 一条 ADB 流（一次 shell 命令、一次文件推送）
final class AdbStream {
    let localId: Int
    var remoteId: UInt32 = 0
    var output = Data()
    let cond = NSCondition()
    var opened = false
    var closed = false
    var ackCount = 0

    init(localId: Int) {
        self.localId = localId
    }
}

/// ADB 主机端实现（TCP 版）。
///
/// 协议流程：CNXN 握手 → 设备回 AUTH/TOKEN → 用 RSA 私钥签名 → 若被拒再送公钥
/// 等车机弹窗确认 → CNXN 建立 → 后续用 OPEN/WRTE/OKAY/CLSE 开流跑命令。
final class AdbClient {

    // MARK: 协议常量

    private static let A_CNXN: UInt32 = 0x4E584E43
    private static let A_AUTH: UInt32 = 0x48545541
    private static let A_OPEN: UInt32 = 0x4E45504F
    private static let A_OKAY: UInt32 = 0x59414B4F
    private static let A_CLSE: UInt32 = 0x45534C43
    private static let A_WRTE: UInt32 = 0x45545257

    private static let AUTH_TOKEN: UInt32 = 1
    private static let AUTH_SIGNATURE: UInt32 = 2
    private static let AUTH_RSAPUBLICKEY: UInt32 = 3

    private static let version: UInt32 = 0x01000000
    private static let hostMaxPayload: UInt32 = 256 * 1024

    /// stdin 直传的体积上限。超过这个大小，定制 adbd 的 shell 流缓冲扛不住
    /// （实测 84MB 传两遍各 47 秒、输出为空、流被掐断），大包一律走文件路径。
    private static let stdinMaxSize: Int64 = 4 * 1024 * 1024

    /// 合法 ADB 消息的负载上限。超过就说明协议错位了（长度字段读到了别的东西）。
    private static let maxPayloadLimit: UInt32 = 4 * 1024 * 1024

    /// 超过这个大小就分片传输（每片独立连接，断了只重传那一片）
    private static let chunkThreshold: Int64 = 32 * 1024 * 1024

    /// 分片大小
    private static let chunkSize: Int64 = 8 * 1024 * 1024

    /// 空闲多久才发一次保活。这台 adbd 收到 CNXN 会关流，所以要尽量少发。
    private static let heartbeatIdleThreshold: TimeInterval = 60

    /// 最近一次通信时间（发或收都算），心跳按需触发用
    private let activityLock = NSLock()
    private var lastActivity = Date()

    private static let SYNC_SEND: UInt32 = 0x444E4553
    private static let SYNC_DATA: UInt32 = 0x41544144
    private static let SYNC_DONE: UInt32 = 0x454E4F44

    private static let syncChunk = 64 * 1024
    private static let heartbeatInterval: TimeInterval = 8

    // MARK: 状态

    enum AdbError: LocalizedError {
        case message(String)
        var errorDescription: String? {
            switch self {
            case .message(let m): return m
            }
        }
    }

    /// 当前连接用的 socket。
    /// ★ 每次重连都换一个**新对象**（不是清空复用）：旧读线程还阻塞在旧 socket 的
    /// readExact 上，它醒来后若读到新连接的数据就会造成协议错位
    /// （真机日志：「协议错位（消息长度 959799907 字节）」—— 那数字其实是 APK 内容片段）。
    private var socket = AdbSocket()
    /// 连接代次：每次连接 +1，读线程只认自己那一代
    private var connectionGeneration: UInt64 = 0
    private var maxData: UInt32 = 4096
    private var nextLocalId = 1
    private var streams: [Int: AdbStream] = [:]
    private let streamsLock = NSLock()
    private let idLock = NSLock()
    private var readerThread: Thread?
    private var heartbeatTimer: DispatchSourceTimer?
    private var running = false

    private(set) var isConnected = false
    private(set) var deviceName = ""
    private(set) var deviceIP = ""
    private(set) var devicePort: UInt16 = 5555

    /// 长安车机定制 shell 需要密码，与电脑版 stdin 管道输入的 adb36987 一致
    var shellPassword = "adb36987"

    var onLog: ((String) -> Void)?
    var onConnectionLost: ((String) -> Void)?

    private func log(_ message: String) {
        onLog?(message)
    }

    // MARK: 连接

    func connect(host: String, port: UInt16, timeout: TimeInterval = 8) async throws {
        try await runBlocking {
            try self.connectBlocking(host: host, port: port, timeout: timeout)
        }
    }

    private func connectBlocking(host: String, port: UInt16, timeout: TimeInterval) throws {
        disconnect(silent: true)
        connectionGeneration &+= 1
        let generation = connectionGeneration
        // 新建 socket 对象：旧读线程继续读它自己那个旧 fd，不会抢到新连接的数据
        socket = AdbSocket()

        log("连接 \(host):\(port) ...")
        try socket.connect(host: host, port: port, timeout: timeout)
        log("TCP 已建立，开始 ADB 握手")

        do {
            try performHandshake()
        } catch {
            socket.close()
            throw error
        }

        deviceIP = host
        devicePort = port
        isConnected = true
        startReader(generation: generation)
        startHeartbeat()
        log("ADB 已连接：\(deviceName.isEmpty ? host : deviceName)")
    }

    func disconnect(silent: Bool = false) {
        let wasConnected = isConnected
        isConnected = false
        running = false
        stopHeartbeat()
        socket.close()

        streamsLock.lock()
        let all = streams
        streams.removeAll()
        streamsLock.unlock()
        for (_, stream) in all {
            stream.cond.lock()
            stream.closed = true
            stream.cond.broadcast()
            stream.cond.unlock()
        }

        readerThread = nil
        if wasConnected && !silent {
            log("连接已断开")
        }
    }

    /// 换一条干净连接（同步版，只能在后台线程调用）。
    /// 这台定制 adbd 在 shell 流关闭后常把整条 TCP 丢掉，复用半死连接发回读命令
    /// 会「连接已断开」，所以发完数据要重连再回读校验。
    private func reconnect() {
        guard !deviceIP.isEmpty, devicePort > 0 else { return }
        let host = deviceIP
        let port = devicePort
        try? connectBlocking(host: host, port: port, timeout: 8)
    }

    /// 换一条干净连接（异步版）。
    /// ★ 千万别在主线程上同步重连：连接失败时 connectBlocking 会阻塞到超时（8 秒），
    /// 主线程一卡，界面无响应、看门狗也跑不起来（AppState 的安装流程就在主 actor 上）。
    private func reconnectAsync() async {
        guard !deviceIP.isEmpty, devicePort > 0 else { return }
        let host = deviceIP
        let port = devicePort
        try? await runBlocking {
            try self.connectBlocking(host: host, port: port, timeout: 8)
        }
    }

    // MARK: 握手

    private func performHandshake() throws {
        var banner = Array("host::features=shell_v2,cmd,stat_v2,ls_v2,fixed_push_mkdir,apex,abb,abb_exec".utf8)
        banner.append(0)
        try sendMessage(Self.A_CNXN, Self.version, Self.hostMaxPayload, banner)

        let (cmd, arg0, arg1, data) = try readMessage(timeout: 10)
        log("握手响应 cmd=0x\(String(cmd, radix: 16)) arg0=\(arg0) arg1=\(arg1)")

        if cmd == Self.A_AUTH && arg0 == Self.AUTH_TOKEN {
            log("车机要求 RSA 认证")
            try handleAuth(token: data)
        } else if cmd == Self.A_CNXN {
            maxData = max(4096, min(arg1, Self.hostMaxPayload))
            deviceName = Self.parseBanner(data)
            log("无需认证，maxData=\(maxData)")
        } else {
            throw AdbError.message("未知握手响应 0x\(String(cmd, radix: 16))")
        }
    }

    private func handleAuth(token: [UInt8]) throws {
        let key = try AdbKey.loadOrCreate()
        let signature = try AdbKey.sign(token: token, privateKey: key)
        try sendMessage(Self.A_AUTH, Self.AUTH_SIGNATURE, 0, Array(signature))

        var (cmd, arg0, arg1, data) = try readMessage(timeout: 10)
        if cmd == Self.A_CNXN {
            maxData = max(4096, min(arg1, Self.hostMaxPayload))
            deviceName = Self.parseBanner(data)
            log("签名认证通过，maxData=\(maxData)")
            return
        }

        guard cmd == Self.A_AUTH && arg0 == Self.AUTH_TOKEN else {
            throw AdbError.message("认证失败，车机响应异常")
        }

        log("首次连接，正在把公钥送到车机，请在车机屏幕上点「允许」")
        let payload = try AdbKey.publicKeyPayload(privateKey: key)
        try sendMessage(Self.A_AUTH, Self.AUTH_RSAPUBLICKEY, 0, payload)

        (cmd, arg0, arg1, data) = try readMessage(timeout: 60)
        guard cmd == Self.A_CNXN else {
            throw AdbError.message("车机未确认公钥，请重试并在车机上点击允许调试")
        }
        maxData = max(4096, min(arg1, Self.hostMaxPayload))
        deviceName = Self.parseBanner(data)
        log("公钥认证通过，maxData=\(maxData)")
    }

    // MARK: 消息收发

    private func sendMessage(_ cmd: UInt32, _ arg0: UInt32, _ arg1: UInt32, _ data: [UInt8]) throws {
        var frame = [UInt8]()
        frame.reserveCapacity(24 + data.count)
        frame.append(contentsOf: LE.u32(cmd))
        frame.append(contentsOf: LE.u32(arg0))
        frame.append(contentsOf: LE.u32(arg1))
        frame.append(contentsOf: LE.u32(UInt32(data.count)))
        frame.append(contentsOf: LE.u32(Self.checksum(data)))
        frame.append(contentsOf: LE.u32(cmd ^ 0xFFFF_FFFF))
        frame.append(contentsOf: data)
        try socket.writeAll(frame)
        touchActivity()
    }

    /// 记录最近一次通信时间
    private func touchActivity() {
        activityLock.lock()
        lastActivity = Date()
        activityLock.unlock()
    }

    /// 已经空闲了多少秒
    private var idleSeconds: TimeInterval {
        activityLock.lock()
        defer { activityLock.unlock() }
        return Date().timeIntervalSince(lastActivity)
    }

    private func readMessage(timeout: TimeInterval) throws -> (UInt32, UInt32, UInt32, [UInt8]) {
        let header = try socket.readExact(24, timeout: timeout)
        let cmd = LE.readU32(header, 0)
        let arg0 = LE.readU32(header, 4)
        let arg1 = LE.readU32(header, 8)
        let dLen = LE.readU32(header, 12)
        var data = [UInt8]()
        if dLen > 0 {
            data = try socket.readExact(Int(dLen), timeout: timeout)
        }
        return (cmd, arg0, arg1, data)
    }

    private static func checksum(_ data: [UInt8]) -> UInt32 {
        var sum: UInt32 = 0
        for byte in data {
            sum = sum &+ UInt32(byte)
        }
        return sum
    }

    // MARK: 读取线程

    private func startReader(generation: UInt64) {
        running = true
        let thread = Thread { [weak self] in
            self?.readerLoop(generation: generation)
        }
        thread.name = "adb-reader"
        thread.stackSize = 512 * 1024
        readerThread = thread
        thread.start()
    }

    private func readerLoop(generation: UInt64) {
        // 绑定本代 socket 与代次：重连后旧线程只会退出，不会去读新连接的数据
        let mySocket = socket
        while running && isConnected && generation == connectionGeneration {
            // 消息头用短超时轮询：ADB 空闲时本来就没有数据，超时属于正常，不能当断线
            let header: [UInt8]
            do {
                header = try mySocket.readExact(24, timeout: 1.5)
            } catch AdbSocket.SocketError.timeout {
                continue
            } catch {
                guard running && isConnected && generation == connectionGeneration else { break }
                isConnected = false
                let reason = (error as? LocalizedError)?.errorDescription ?? "连接中断"
                log("读取线程退出：\(reason)")
                DispatchQueue.main.async { [weak self] in
                    self?.onConnectionLost?(reason)
                }
                break
            }

            let cmd = LE.readU32(header, 0)
            let arg0 = LE.readU32(header, 4)
            let arg1 = LE.readU32(header, 8)
            let dLen = LE.readU32(header, 12)

            // 负载长度明显不合法 = 协议已错位（长度字段里装的是别的东西）。
            // 真机日志见过「读取负载失败（1919252000 字节）」—— 那数字其实是 APK 内容片段。
            // 这种情况下死等 30 秒毫无意义，直接判定错位并断开，让上层重连。
            if dLen > Self.maxPayloadLimit {
                isConnected = false
                let reason = "协议错位（消息长度 \(dLen) 字节）"
                log(reason)
                DispatchQueue.main.async { [weak self] in
                    self?.onConnectionLost?(reason)
                }
                break
            }

            // 头已消费，负载必须读完，否则后续消息全部错位
            var data = [UInt8]()
            if dLen > 0 {
                do {
                    // 负载超时放宽到 120 秒：`dumpsys package packages` 这类命令输出很大，
                    // 30 秒读不完会被误判成断连。
                    data = try mySocket.readExact(Int(dLen), timeout: 120)
                } catch {
                    guard running && isConnected else { break }
                    isConnected = false
                    let reason = "读取负载失败（\(dLen) 字节）"
                    log(reason)
                    DispatchQueue.main.async { [weak self] in
                        self?.onConnectionLost?(reason)
                    }
                    break
                }
            }

            handleMessage(cmd: cmd, arg0: arg0, arg1: arg1, data: data)
            touchActivity()
        }
    }

    private func handleMessage(cmd: UInt32, arg0: UInt32, arg1: UInt32, data: [UInt8]) {
        switch cmd {
        case Self.A_OKAY:
            guard let stream = stream(arg1) else { return }
            stream.cond.lock()
            stream.remoteId = arg0
            stream.opened = true
            stream.ackCount += 1
            stream.cond.broadcast()
            stream.cond.unlock()

        case Self.A_WRTE:
            guard let stream = stream(arg1) else {
                try? sendMessage(Self.A_CLSE, arg1, arg0, [])
                return
            }
            stream.cond.lock()
            stream.output.append(contentsOf: data)
            stream.cond.broadcast()
            stream.cond.unlock()
            try? sendMessage(Self.A_OKAY, arg1, arg0, [])

        case Self.A_CLSE:
            guard let stream = stream(arg1) else { return }
            stream.cond.lock()
            stream.closed = true
            stream.cond.broadcast()
            stream.cond.unlock()
            try? sendMessage(Self.A_CLSE, arg1, arg0, [])

        case Self.A_CNXN:
            break

        case Self.A_AUTH:
            log("车机重新请求认证（adbd 可能重启）")

        default:
            break
        }
    }

    private func stream(_ localId: UInt32) -> AdbStream? {
        streamsLock.lock()
        defer { streamsLock.unlock() }
        return streams[Int(localId)]
    }

    private func removeStream(_ localId: Int) {
        streamsLock.lock()
        streams.removeValue(forKey: localId)
        streamsLock.unlock()
    }

    // MARK: 心跳

    private func startHeartbeat() {
        stopHeartbeat()
        let timer = DispatchSource.makeTimerSource(queue: DispatchQueue(label: "adb.heartbeat"))
        timer.schedule(deadline: .now() + Self.heartbeatInterval, repeating: Self.heartbeatInterval)
        timer.setEventHandler { [weak self] in
            guard let self = self, self.isConnected else { return }
            // ★ 有 shell 活动（写文件 / 跑命令）时**不要**发心跳。
            // 这台定制 adbd 收到 host 的 CNXN 会把当前 shell 流直接关掉 —— 真机实测：
            // 传大包时每 8 秒（心跳周期）准时断一次，文件只落盘开头一小截。
            if self.isBusyForHeartbeat { return }
            // ★ 而且只在「真的空闲很久」时才发：CNXN 本身会让这台 adbd 关流，
            // 频繁发等于自己搞自己。只在超过空闲阈值时保活一次。
            guard self.idleSeconds >= Self.heartbeatIdleThreshold else { return }
            var banner = Array("host::".utf8)
            banner.append(0)
            try? self.sendMessage(Self.A_CNXN, Self.version, Self.hostMaxPayload, banner)
        }
        timer.resume()
        heartbeatTimer = timer
    }

    /// 正在进行的 shell 活动数（写文件 / 执行命令）。>0 时暂停心跳。
    private let busyLock = NSLock()
    private var busyCount = 0

    private func beginBusy() {
        busyLock.lock()
        busyCount += 1
        busyLock.unlock()
    }

    private func endBusy() {
        busyLock.lock()
        if busyCount > 0 { busyCount -= 1 }
        busyLock.unlock()
    }

    /// 心跳线程用：当前是否有 shell 活动
    private var isBusyForHeartbeat: Bool {
        busyLock.lock()
        defer { busyLock.unlock() }
        return busyCount > 0
    }

    private func stopHeartbeat() {
        heartbeatTimer?.cancel()
        heartbeatTimer = nil
    }

    // MARK: 流操作

    private func openStream(_ destination: String) throws -> AdbStream {
        guard isConnected else { throw AdbError.message("未连接车机") }

        idLock.lock()
        nextLocalId += 1
        let localId = nextLocalId
        idLock.unlock()

        let stream = AdbStream(localId: localId)
        streamsLock.lock()
        streams[localId] = stream
        streamsLock.unlock()

        var payload = Array(destination.utf8)
        payload.append(0)
        do {
            try sendMessage(Self.A_OPEN, UInt32(localId), 0, payload)
        } catch {
            removeStream(localId)
            throw error
        }

        stream.cond.lock()
        let deadline = Date().addingTimeInterval(10)
        while !stream.opened && !stream.closed {
            if !stream.cond.wait(until: deadline) { break }
        }
        let ok = stream.opened
        stream.cond.unlock()

        if !ok {
            removeStream(localId)
            throw AdbError.message("打开流超时（\(destination.prefix(32))）")
        }
        return stream
    }

    private func closeStream(_ stream: AdbStream) {
        try? sendMessage(Self.A_CLSE, UInt32(stream.localId), stream.remoteId, [])
        removeStream(stream.localId)
        stream.cond.lock()
        stream.closed = true
        stream.cond.broadcast()
        stream.cond.unlock()
    }

    /// 写数据到流，每块等车机 OKAY 再发下一块
    private func syncWrite(_ stream: AdbStream, _ data: [UInt8]) throws {
        var offset = 0
        while offset < data.count {
            guard isConnected else { throw AdbError.message("连接已断开") }
            // 固定 64KB 一块（与安卓版车机商店 pushViaShell 一致）。
            // 之前按 maxData(256KB) 发，这台定制 adbd 扛不住大块 WRTE，中途会掐流。
            let len = min(Self.syncChunk, data.count - offset)
            let chunk = Array(data[offset..<(offset + len)])

            stream.cond.lock()
            let target = stream.ackCount + 1
            stream.cond.unlock()

            try sendMessage(Self.A_WRTE, UInt32(stream.localId), stream.remoteId, chunk)

            stream.cond.lock()
            let deadline = Date().addingTimeInterval(30)
            while stream.ackCount < target && !stream.closed {
                if !stream.cond.wait(until: deadline) { break }
            }
            // ★ 流被关闭 = 写入失败。以前这里写 `|| stream.closed`，把"adbd 掐了流"
            // 当成"这块写成功了"，于是把后面几十 MB 继续往死流里灌（白等一分钟），
            // 结果车机上的文件只有开头一小截，wc -c 才发现对不上。
            let acked = stream.ackCount >= target
            let closed = stream.closed
            stream.cond.unlock()

            if closed {
                throw AdbError.message("车机中断了数据流（已发送 \(offset) / \(data.count) 字节）")
            }
            if !acked { throw AdbError.message("写入确认超时（已发送 \(offset) / \(data.count) 字节）") }
            offset += len
        }
    }

    // MARK: Shell

    func shell(_ command: String, timeout: TimeInterval = 30) async throws -> String {
        try await runBlocking {
            try self.shellBlocking(command, timeout: timeout)
        }
    }

    private func shellBlocking(_ command: String, timeout: TimeInterval) throws -> String {
        // 命令执行期间暂停心跳：这台 adbd 收到 CNXN 会关掉当前 shell 流
        beginBusy()
        defer { endBusy() }

        let stream = try openStream("shell:" + command)
        defer { closeStream(stream) }

        // 定制 adbd 在执行前会要求输入密码
        try syncWrite(stream, Array((shellPassword + "\n").utf8))

        return readStreamOutput(stream, timeout: timeout)
    }

    /// 读完 shell 流的输出（等车机关闭流或超时）
    private func readStreamOutput(_ stream: AdbStream, timeout: TimeInterval) -> String {
        stream.cond.lock()
        let deadline = Date().addingTimeInterval(timeout)
        while !stream.closed {
            if !stream.cond.wait(until: deadline) { break }
        }
        stream.cond.unlock()

        let text = String(data: stream.output, encoding: .utf8) ?? ""
        return cleanShellOutput(text)
    }

    /// 过滤密码提示行，并把密码打码
    private func cleanShellOutput(_ output: String) -> String {
        if output.isEmpty { return "命令已执行" }
        var kept: [String] = []
        for line in output.components(separatedBy: "\n") {
            let lower = line.lowercased()
            if lower.contains("password") || line.contains("密码") { continue }
            kept.append(line)
        }
        var result = kept.joined(separator: "\n").trimmingCharacters(in: .whitespacesAndNewlines)
        if result.isEmpty { return "命令已执行" }
        let pwd = shellPassword.trimmingCharacters(in: .whitespaces)
        if !pwd.isEmpty {
            result = result.replacingOccurrences(of: pwd, with: "******")
        }
        return result
    }

    // MARK: 文件推送

    /// 开一条 raw shell 流（无 PTY，字节直通），命令末尾补换行。
    /// 传二进制数据必须走 raw：普通 shell 流带 PTY，行缓冲会把数据按行切分、
    /// 还会做回显/转义，APK 字节会被改坏。
    private func openRawShell(_ command: String) throws -> AdbStream {
        try openStream("shell,raw:" + command + "\n")
    }

    /// ★ 用 shell 自己的 stdin 把文件写到车机（绕开 sync 落盘文件读不了的问题）。
    ///
    /// 这台定制 adbd：sync push 写出的文件由 adbd 以 root 身份落盘，umask 把 mode
    /// 削成 root 独占，system_server 打开必然 "Can't open file"（车机商店 v77 真机实证）。
    /// 改成开一条 raw shell 流跑 `cat > 目标文件`，写文件的进程是 shell 自己（uid=2000），
    /// 文件属主 shell、权限按 shell 的 umask，system_server 读得到。
    ///
    /// 要点：
    /// - 末尾必须发 A_CLSE，adbd 才会给 shell 的 stdin 发 EOF，cat 才退出、文件才落盘。
    /// - 这台定制 adbd 建 shell 会话时会把 stdin 第一行读走当密码；密码是纯 ASCII 一行，
    ///   落在 cat 启动之前，不会混进文件内容。
    /// - 关流后定制 adbd 常把整条 TCP 丢掉 → 重连后再回读 `wc -c` 校验字节数。
    func pushViaShell(localURL: URL,
                      remotePath: String,
                      mode: Int = 0o644,
                      progress: ((Double) -> Void)? = nil) async -> Bool {
        guard let total = fileSize(localURL), total > 0 else { return false }
        lastWriteError = ""

        // ★ 大文件分片传：整包传 146MB 要一分钟，中途断一次就得从头再来。
        // 分成 8MB 一片，每片独立连接、独立校验，断了只重传那一片。
        if total > Self.chunkThreshold {
            return await pushViaShellChunked(localURL: localURL, remotePath: remotePath,
                                            total: total, progress: progress)
        }

        guard await writeRange(localURL: localURL, remotePath: remotePath, offset: 0, length: total,
                               onProgress: { p in progress?(p) }) else {
            return false
        }
        guard await verifyRemote(localURL: localURL, remotePath: remotePath, total: total) else {
            return false
        }
        _ = try? await shell("chmod \(String(mode, radix: 8)) \(quote(remotePath)) 2>/dev/null", timeout: 10)
        return true
    }

    /// 分片传输大文件：逐片写入 → 车机侧合并 → 校验
    private func pushViaShellChunked(localURL: URL,
                                     remotePath: String,
                                     total: Int64,
                                     progress: ((Double) -> Void)?) async -> Bool {
        let chunkSize = Self.chunkSize
        let partCount = Int((total + chunkSize - 1) / chunkSize)
        log("安装包 \(total / 1024 / 1024) MB，分 \(partCount) 片传输")

        var parts: [String] = []
        var sent: Int64 = 0
        for index in 0..<partCount {
            let offset = Int64(index) * chunkSize
            let length = min(chunkSize, total - offset)
            let partPath = "\(remotePath).p\(index)"

            var ok = false
            for _ in 1...3 {
                let base = Double(sent)
                let size = Double(length)
                let whole = Double(total)
                if await writeRange(localURL: localURL, remotePath: partPath, offset: offset, length: length,
                                    onProgress: { p in progress?((base + size * p) / whole * 0.9) }) {
                    ok = true
                    break
                }
                log("第 \(index + 1)/\(partCount) 片失败，重试")
            }
            if !ok {
                log("第 \(index + 1)/\(partCount) 片写入失败，放弃")
                await cleanupParts(parts + [partPath])
                _ = try? await shell("rm -f \(quote(remotePath)) 2>/dev/null", timeout: 20)
                lastWriteError = "第 \(index + 1)/\(partCount) 片传输失败"
                return false
            }
            parts.append(partPath)
            sent += length
            progress?(Double(sent) / Double(total) * 0.9)
        }

        // 车机侧合并
        let list = parts.map { quote($0) }.joined(separator: " ")
        log("合并分片…")
        _ = try? await shell("cat \(list) > \(quote(remotePath)) 2>/dev/null", timeout: 300)

        guard await verifyRemote(localURL: localURL, remotePath: remotePath, total: total) else {
            await cleanupParts(parts)
            _ = try? await shell("rm -f \(quote(remotePath)) 2>/dev/null", timeout: 20)
            return false
        }
        await cleanupParts(parts)
        return true
    }

    /// 删除分片文件（不碰合并出来的目标文件）
    private func cleanupParts(_ parts: [String]) async {
        guard !parts.isEmpty else { return }
        let quoted = parts.map { quote($0) }.joined(separator: " ")
        _ = try? await shell("rm -f \(quoted) 2>/dev/null", timeout: 30)
    }

    /// 把本地文件的 [offset, offset+length) 写到车机 remotePath，并回读字节数校验
    private func writeRange(localURL: URL,
                            remotePath: String,
                            offset: Int64,
                            length: Int64,
                            onProgress: ((Double) -> Void)? = nil) async -> Bool {
        let errPath = remotePath + ".err"

        for _ in 1...3 {
            // 每次重试都重开一条干净连接：上一条流可能已被 adbd 掐断。
            // ★ 必须用异步版：同步重连在连接失败时会阻塞到超时，把主线程卡死。
            await reconnectAsync()
            // 传输期间暂停心跳：这台 adbd 收到 CNXN 会关掉当前 shell 流
            beginBusy()
            var wroteOk = false
            do {
                wroteOk = try await runBlocking { () throws -> Bool in
                    // stderr 单独收进文件：cat 报「No space left on device」之类要靠它才看得到
                    let stream = try self.openRawShell("cat > \(remotePath) 2> \(errPath)")
                    // 先送密码（被 adbd 消费掉，不会进文件）
                    try? self.syncWrite(stream, Array((self.shellPassword + "\n").utf8))

                    let handle = try FileHandle(forReadingFrom: localURL)
                    defer { try? handle.close() }
                    if offset > 0 { try handle.seek(toOffset: UInt64(offset)) }

                    var remaining = length
                    var sent: Int64 = 0
                    var lastPct = -1
                    while remaining > 0 {
                        let want = Int(min(Int64(Self.syncChunk), remaining))
                        guard let chunk = try handle.read(upToCount: want), !chunk.isEmpty else { break }
                        try self.syncWrite(stream, Array(chunk))
                        remaining -= Int64(chunk.count)
                        sent += Int64(chunk.count)
                        // 进度回调按百分比节流，别把主线程塞满
                        let pct = Int(Double(sent) / Double(length) * 100)
                        if pct != lastPct {
                            lastPct = pct
                            onProgress?(Double(sent) / Double(length))
                        }
                    }

                    // 关流 → adbd 给 stdin 发 EOF → cat 退出 → 文件落盘
                    self.closeStream(stream)
                    try? Thread.sleep(forTimeInterval: 0.4)

                    // 关流后重连，再回读字节数
                    self.reconnect()
                    let out = (try? self.shellBlocking("wc -c < \(self.quote(remotePath)) 2>&1", timeout: 20)) ?? ""
                    let got = out.split(separator: "\n")
                        .compactMap { Int($0.trimmingCharacters(in: .whitespaces)) }
                        .first ?? -1
                    if got != length {
                        let err = (try? self.shellBlocking("cat \(self.quote(errPath)) 2>/dev/null", timeout: 10)) ?? ""
                        if !err.isEmpty && err != "命令已执行" {
                            self.log("写入 \(remotePath) 失败（实得 \(got) / 期望 \(length)）：\(err)")
                            self.lastWriteError = err
                        } else {
                            self.log("写入 \(remotePath) 字节数不符：期望 \(length)，实得 \(got)")
                        }
                        return false
                    }
                    return true
                }
            } catch {
                log("shell 写入异常：\(error.localizedDescription)")
            }
            endBusy()
            if wroteOk { return true }
            // 重试前重开一条干净连接（异步版，别在主线程上阻塞）
            await reconnectAsync()
        }
        return false
    }

    /// 校验车机上的文件：大小 + md5 内容
    private func verifyRemote(localURL: URL, remotePath: String, total: Int64) async -> Bool {
        let out = (try? await shell("wc -c < \(quote(remotePath)) 2>&1", timeout: 30)) ?? ""
        let got = out.split(separator: "\n")
            .compactMap { Int($0.trimmingCharacters(in: .whitespaces)) }
            .first ?? -1
        if got != total {
            log("车机文件大小不符：期望 \(total)，实得 \(got)")
            lastWriteError = "车机上的安装包大小不对（\(got) / \(total)）"
            return false
        }

        // 内容校验：车机上的 md5 与本地比对。
        // raw 模式若没生效（这台定制 adbd 可能退回 PTY），二进制会被行处理改写，
        // 大小可能对、内容却是坏的 —— 靠 md5 才看得出来。
        if let localMd5 = Self.md5Hex(of: localURL) {
            let md5Out = (try? await shell("md5sum \(quote(remotePath)) 2>/dev/null | head -1", timeout: 180)) ?? ""
            let remoteMd5 = md5Out.split(whereSeparator: { $0 == " " || $0 == "\n" || $0 == "\t" })
                .first.map(String.init)
            if let remoteMd5 = remoteMd5, !remoteMd5.isEmpty {
                if localMd5 == remoteMd5 {
                    log("内容校验通过（md5 \(localMd5.prefix(8))…）")
                } else {
                    log("⚠ 内容校验不一致：本地 \(localMd5) / 车机 \(remoteMd5)")
                    lastWriteError = "传输过程中数据被改写（raw 通道可能未生效）"
                    return false
                }
            }
        }

        // 刷盘：FUSE（/storage/emulated/0）写入后数据可能还在缓存里，
        // system_server 立刻 open 会读不到；sync 一下再装
        _ = try? await shell("sync \(quote(remotePath)) 2>/dev/null", timeout: 60)
        try? await Task.sleep(nanoseconds: 800_000_000)
        return true
    }

    /// 最近一次写入失败的原始错误（用于给用户看）
    private(set) var lastWriteError = ""

    /// 写安装包前先看车机空间，不够就直接说清楚
    private func logDiskSpace() async {
        let out = (try? await shell("df -k /data /storage/emulated/0 2>&1 | tail -6", timeout: 15)) ?? ""
        if out.isEmpty { return }
        log("车机空间：\n" + out)
    }

    private func fileSize(_ url: URL) -> Int64? {
        let attrs = try? FileManager.default.attributesOfItem(atPath: url.path)
        return (attrs?[.size] as? NSNumber)?.int64Value
    }

    /// 流式算本地文件 md5（不把整个文件读进内存）
    static func md5Hex(of url: URL) -> String? {
        guard let handle = try? FileHandle(forReadingFrom: url) else { return nil }
        defer { try? handle.close() }
        var hasher = Insecure.MD5()
        while true {
            guard let chunk = try? handle.read(upToCount: 1 << 20), !chunk.isEmpty else { break }
            hasher.update(data: chunk)
        }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }

    /// ⚠ sync 协议推送：当前**不可用**，别再调用。
    /// 原因：读线程把收到的数据一律按 ADB 消息（24 字节头）解析，而 sync 协议的
    /// 响应是 8 字节头的 SYNC 包 → 解析必然错位 → 连接直接崩。
    /// 要推文件请用 `pushViaShell`（raw shell + cat）。
    func push(localURL: URL,
              remotePath: String,
              mode: Int = 0o644,
              progress: ((Double) -> Void)? = nil) async throws {
        try await runBlocking {
            try self.pushBlocking(localURL: localURL, remotePath: remotePath, mode: mode, progress: progress)
        }
    }

    private func pushBlocking(localURL: URL,
                              remotePath: String,
                              mode: Int,
                              progress: ((Double) -> Void)?) throws {
        let handle = try FileHandle(forReadingFrom: localURL)
        defer { try? handle.close() }
        let attrs = try? FileManager.default.attributesOfItem(atPath: localURL.path)
        let total = (attrs?[.size] as? NSNumber)?.int64Value ?? 0

        let stream = try openStream("sync:")
        defer { closeStream(stream) }

        let sendHeader = remotePath + "," + String(mode, radix: 8)
        let headerBytes = Array(sendHeader.utf8)
        var sendFrame = LE.u32(Self.SYNC_SEND) + LE.u32(UInt32(headerBytes.count))
        sendFrame.append(contentsOf: headerBytes)
        try syncWrite(stream, sendFrame)

        var sent: Int64 = 0
        while true {
            let chunk = try CloudCrypto.readFully(handle, count: Self.syncChunk)
            if chunk.isEmpty { break }
            var dataFrame = LE.u32(Self.SYNC_DATA) + LE.u32(UInt32(chunk.count))
            dataFrame.append(contentsOf: chunk)
            try syncWrite(stream, dataFrame)
            sent += Int64(chunk.count)
            if total > 0 {
                progress?(min(1.0, Double(sent) / Double(total)))
            }
        }

        let now = UInt32(truncatingIfNeeded: Int(Date().timeIntervalSince1970))
        var doneFrame = LE.u32(Self.SYNC_DONE)
        doneFrame.append(contentsOf: LE.u32(now))
        try syncWrite(stream, doneFrame)

        Thread.sleep(forTimeInterval: 0.4)
    }

    // MARK: 高层操作

    /// 安装结果：成功 / 失败（带原因摘要，便于直接给用户看）
    enum InstallOutcome {
        case success
        case failed(String)
    }

    /// 推包到车机并安装；返回是否成功
    func installApk(localURL: URL,
                    pkg: String,
                    progress: ((Double) -> Void)? = nil) async throws -> InstallOutcome {
        let size = fileSize(localURL) ?? 0

        // ★ 不走 stdin 直传：这台定制 adbd 的 shell 流扛不住 APK 数据
        // （实测 1.8MB 与 84MB 都是 2~3 秒就断流、pm 收不到数据、输出为空）。
        // shell 自写文件已被小包实测证明可行，直接走文件路径。
        if size > Self.stdinMaxSize {
            log("安装包 \(size / 1024 / 1024) MB")
        }

        // ② 落盘再装。
        // /data/local/tmp 是 pm 官方推荐目录：真实文件系统、无 FUSE 缓存、大文件不会被 writeback 坑；
        // 文件由 shell 自己写（属主 shell、权限正常）→ system_server 读得到。
        // /storage/emulated/0 是 FUSE（sdcardfs），大文件写完可能要等 writeback，system_server 抢读会失败。
        let remoteName = Self.safeRemoteName(localURL.lastPathComponent)
        let candidates = ["/data/local/tmp/" + remoteName, "/storage/emulated/0/" + remoteName]

        await logDiskSpace()

        var ok = false
        var lastError = ""
        for remotePath in candidates {
            log("推送安装包：\(localURL.lastPathComponent) → \(remotePath)")
            // 先用 shell 自写：sync 落盘的文件属主 root、mode 被削成独占，
            // system_server 打开必然报 Can't open file；shell 自己写的文件才读得到
            // ★ 只用 shell 自写。sync 协议这条路在这套实现里不能用：
            // 读线程把收到的数据一律按 ADB 消息（24 字节头）解析，而 sync 协议的
            // 响应是 8 字节头的 SYNC 包 → 必然错位 → 连接直接崩
            // （日志里的「读取负载失败（1919954543 字节）」就是这个，长度值是 APK 内容片段）。
            let wrote = await pushViaShell(localURL: localURL, remotePath: remotePath, mode: 0o644) { value in
                progress?(value * 0.7)
            }
            if !wrote {
                lastError = lastWriteError.isEmpty
                    ? "安装包没能写到车机（" + remotePath + "）"
                    : "安装包没能写到车机：" + lastWriteError
                continue
            }

            log("安装中，请稍候")
            var out = try await shell("pm install -r -d -t \(quote(remotePath))", timeout: 180)
            log("pm install：\(out)")
            if out.contains("avc:") {
                log("（上面 avc 是 SELinux 审计记录，permissive 模式只记录不拦截，不代表失败）")
            }
            // 大文件走 FUSE（/storage/emulated/0）时，写完到真正落盘有延迟，
            // system_server 立刻 open 会报 Can't open file —— 等几秒再试一次。
            if Self.cannotOpenFile(out) {
                log("车机暂时打不开这个文件，等 4 秒再试一次")
                try? await Task.sleep(nanoseconds: 4_000_000_000)
                out = try await shell("pm install -r -d -t \(quote(remotePath))", timeout: 180)
                log("pm install(重试)：\(out)")
            }

            // pm install 的回显并不可靠：有的车机只吐 avc 审计行，甚至完全不回显 Success，
            // 但包其实已经装上了。以「车机上查得到这个包」为准。
            let clean = Self.filterAuditLines(out)
            if clean.contains("Success") {
                ok = true
            } else if clean.contains("Failure") || clean.contains("INSTALL_FAILED") || clean.contains("Error") {
                ok = false
                lastError = Self.errorSummary(clean)
                log("pm install 明确失败，换一个路径再试")
            } else {
                // 没有明确回执（输出为空或被 SELinux 审计行冲掉）：以车机实际包为准
                if pkg.isEmpty {
                    ok = false
                } else {
                    ok = await confirmInstalled(pkg)
                }
                log(ok ? "pm install 未返回明确结果，已通过车机校验确认安装成功"
                       : "pm install 未返回明确结果，车机上未找到该应用")
                if !ok { lastError = "pm install 没有回执，车机上也没查到该应用" }
            }
            if ok { break }
        }

        for remotePath in candidates {
            _ = try? await shell("rm -f \(quote(remotePath))")
        }
        progress?(1.0)
        return ok ? .success : .failed(lastError.isEmpty ? "未知原因，请查看日志" : lastError)
    }

    /// 判断 pm install 是否报「打不开文件」
    static func cannotOpenFile(_ output: String) -> Bool {
        let clean = filterAuditLines(output)
        return clean.contains("Can't open file") || clean.contains("Unable to open file")
    }

    /// 从 pm install 输出里摘一句人话
    static func errorSummary(_ output: String) -> String {
        for line in output.split(separator: "\n") {
            let text = line.trimmingCharacters(in: .whitespaces)
            if text.contains("Can't open file") || text.contains("Unable to open file") {
                return "车机打不开安装包（文件权限/空间问题）"
            }
            if text.contains("No space left") {
                return "车机空间不足，装不下这个包"
            }
            if text.contains("INSTALL_FAILED") || text.contains("Failure") {
                return String(text.prefix(120))
            }
            if text.hasPrefix("Error") {
                return String(text.prefix(120))
            }
        }
        if let first = output.split(separator: "\n").first {
            return String(first.prefix(120))
        }
        return "安装失败"
    }

    /// stdin 直传安装：pm install -r -d -t -S <字节数>
    /// APK 内容直接走 shell 流的 stdin，不在车机文件系统落地，绕开 SELinux 文件读取限制。
    /// ⚠ 已停用（当前无调用点）：实测这台定制 adbd 的 shell 流扛不住 APK 数据，
    /// 1.8MB 与 84MB 都是 2~3 秒流就被掐断、pm 收不到数据、输出为空。
    /// 保留实现供别的车机参考，别在没验证前接回主流程。
    private func installApkViaStdin(localURL: URL,
                                    pkg: String,
                                    progress: ((Double) -> Void)? = nil) async -> Bool {
        guard let attrs = try? FileManager.default.attributesOfItem(atPath: localURL.path),
              let size = (attrs[.size] as? NSNumber)?.intValue, size > 0 else {
            return false
        }

        // 定制 adbd 会把 stdin 第一行当密码消费掉；标准 adbd 不会（那行会被 pm 当成 APK 数据）。
        // 两种都试，用「车机上到底装没装上」判定。
        for withPassword in [true, false] {
            if !withPassword && shellPassword.isEmpty { continue }
            log("用 stdin 直传安装（\(size) 字节，\(withPassword ? "带密码行" : "不带密码行")）")
            do {
                // 同步部分放到后台队列，别在主线程上等车机输出
                let out = try await runBlocking { () throws -> String in
                    // ★ 必须 raw：普通 shell 流带 PTY，行缓冲会按行切分并改写字节，APK 会被写坏
                    let stream = try self.openRawShell("pm install -r -d -t -S \(size)")
                    defer { self.closeStream(stream) }

                    if withPassword {
                        try self.syncWrite(stream, Array((self.shellPassword + "\n").utf8))
                    }

                    let handle = try FileHandle(forReadingFrom: localURL)
                    defer { try? handle.close() }
                    var sent: Int64 = 0
                    while true {
                        let chunk = try CloudCrypto.readFully(handle, count: Self.syncChunk)
                        if chunk.isEmpty { break }
                        try self.syncWrite(stream, Array(chunk))
                        sent += Int64(chunk.count)
                        progress?(Double(sent) / Double(size) * 0.8)
                    }

                    return self.readStreamOutput(stream, timeout: 180)
                }
                log("pm install(stdin)：\(out)")
                let clean = Self.filterAuditLines(out)
                if clean.contains("Success") { return true }
                if !pkg.isEmpty {
                    if await confirmInstalled(pkg) {
                        log("stdin 安装没有回显 Success，但车机上已查到 \(pkg)，按安装成功处理")
                        return true
                    }
                }
            } catch {
                log("stdin 安装异常：\(error.localizedDescription)")
            }
        }
        return false
    }

    /// 远端安全文件名：只保留字母数字下划线连字符，其余换成下划线
    static func safeRemoteName(_ original: String) -> String {
        var base = (original as NSString).deletingPathExtension
        base = base.trimmingCharacters(in: .whitespacesAndNewlines)
        let allowed = CharacterSet(charactersIn:
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")
        var out = ""
        for scalar in base.unicodeScalars {
            out.append(allowed.contains(scalar) ? Character(scalar) : "_")
        }
        if out.isEmpty { out = "install" }
        return out + ".apk"
    }

    /// 过滤 SELinux 审计行。permissive 车机会把 avc denied 打进 shell 输出，
    /// 那只是审计记录，不代表命令失败，不能拿来判成败。
    static func filterAuditLines(_ output: String) -> String {
        output.split(separator: "\n", omittingEmptySubsequences: false)
            .filter { line in
                let lower = line.lowercased()
                return !lower.contains("avc:") && !lower.contains("permissive=") && !lower.contains("audit:")
            }
            .joined(separator: "\n")
    }

    /// 安装后复查：包注册有延迟，最多等约 3 秒
    private func confirmInstalled(_ pkg: String, attempts: Int = 3) async -> Bool {
        for index in 0..<attempts {
            if (try? await isPackageInstalled(pkg)) == true { return true }
            if index < attempts - 1 {
                try? await Task.sleep(nanoseconds: 1_500_000_000)
            }
        }
        return false
    }

    func isPackageInstalled(_ pkg: String) async throws -> Bool {
        guard !pkg.isEmpty else { return false }
        let listed = try await shell("pm list packages \(quote(pkg))")
        if listed.contains("package:\(pkg)") { return true }
        let path = try await shell("pm path \(quote(pkg))")
        return path.contains("package:")
    }

    /// shell 参数转义
    private func quote(_ value: String) -> String {
        return "'" + value.replacingOccurrences(of: "'", with: "'\\''") + "'"
    }

    // MARK: 异步桥

    private func runBlocking<T>(_ work: @escaping () throws -> T) async throws -> T {
        try await withCheckedThrowingContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                do {
                    continuation.resume(returning: try work())
                } catch {
                    continuation.resume(throwing: error)
                }
            }
        }
    }

    // MARK: banner 解析

    /// 从车机 banner 里取型号：ro.product.model > ro.product.name > ro.product.device
    static func parseBanner(_ data: [UInt8]) -> String {
        guard let text = String(data: Data(data), encoding: .utf8) else { return "" }
        for key in ["ro.product.model", "ro.product.name", "ro.product.device"] {
            guard let range = text.range(of: key + "=") else { continue }
            let rest = text[range.upperBound...]
            let value = rest.split(separator: ";").first.map(String.init) ?? String(rest)
            let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
            if !trimmed.isEmpty { return trimmed }
        }
        return ""
    }
}
