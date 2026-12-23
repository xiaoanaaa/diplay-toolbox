package com.shihab.car.installer;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.hardware.usb.UsbConfiguration;
import android.hardware.usb.UsbConstants;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbDeviceConnection;
import android.hardware.usb.UsbEndpoint;
import android.hardware.usb.UsbInterface;
import android.hardware.usb.UsbManager;
import android.os.Build;
import android.os.Bundle;
import android.util.Base64;
import android.util.Log;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.FileWriter;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.PrintWriter;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.math.BigInteger;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.security.KeyFactory;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.Signature;
import java.security.interfaces.RSAPublicKey;
import java.security.spec.PKCS8EncodedKeySpec;
import java.security.spec.X509EncodedKeySpec;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class AdbManager {

    private static final String TAG = "AdbManager";

    private static final int A_CNXN = 0x4e584e43;
    private static final int A_AUTH = 0x48545541;
    private static final int A_OPEN = 0x4e45504f;
    private static final int A_OKAY = 0x59414b4f;
    private static final int A_CLSE = 0x45534c43;
    private static final int A_WRTE = 0x45545257;

    private static final int AUTH_TOKEN = 1;
    private static final int AUTH_SIGNATURE = 2;
    private static final int AUTH_RSAPUBLICKEY = 3;

    private static final int A_VERSION = 0x01000000;
    private static final int MAX_PAYLOAD = 4096;
    private static final int SYNC_DATA_SIZE = 64 * 1024;
    /** 推送前若连接已空闲超过这个毫秒数，先重建连接（这车 adbd 空闲十几秒就把连接丢了） */
    private static final long PUSH_IDLE_REBUILD_MS = 8000L;

    // USB 超时：轮询头用中等超时，数据读取用长超时
    private static final int USB_HEADER_TIMEOUT = 2000;   // 轮询消息头 2s
    private static final int USB_DATA_TIMEOUT = 30000;     // 读数据 30s
    private static final int USB_WRITE_TIMEOUT = 10000;    // 写数据 10s
    /** USB 授权等待上限：部分 ROM 不弹窗也不回执，等太久会像卡死 */
    private static final long PERMISSION_TIMEOUT_MS = 8000;
    private static final int TCP_TIMEOUT = 30000;          // TCP 读数据超时 30s
    private static final int TCP_POLL_TIMEOUT = 1500;      // TCP 轮询消息头 1.5s
    private static final int TCP_CONNECT_TIMEOUT = 8000;   // TCP 建链超时 8s

    // 心跳间隔（毫秒）— 标准 ADB 客户端定期发送 CNXN 保持连接
    private static final long HEARTBEAT_INTERVAL = 8000; // 8 秒

    private static final int SYNC_SEND = 0x444e4553;
    private static final int SYNC_DATA = 0x41544144;
    private static final int SYNC_DONE = 0x454e4f44;

    private static final String USB_PERMISSION_ACTION = "com.shihab.car.installer.USB_PERMISSION";
    /** UsbManager 里没有公开这个常量，但广播确实存在，用字面量接 */
    private static final String ACTION_USB_STATE = "android.hardware.usb.action.USB_STATE";

    private final Context context;
    private UsbManager usbManager;
    private UsbDeviceConnection connection;
    private UsbEndpoint epIn, epOut;
    private UsbDevice currentDevice; // 保存当前设备引用

    /** 最近一次 USB 连接失败的原因（多行，给日志与「USB 检测」用） */
    private volatile String lastUsbError = "";
    /** 系统 ACTION_USB_STATE 快照，能看出是「只充电」还是「已配置」 */
    private volatile String lastUsbState = "";
    private BroadcastReceiver usbEventReceiver;
    private volatile UsbEventListener usbChangeListener;

    /** USB 插拔/状态回调 */
    public interface UsbEventListener { void onUsbEvent(String action); }

    // TCP transport
    private Socket tcpSocket;
    private InputStream tcpIn;
    private OutputStream tcpOut;
    private volatile boolean useTcp = false;
    /** TCP 收包缓冲：一次读可能只拿到半条消息，留在缓冲里下次接着取 */
    private final byte[] tcpBuf = new byte[65536];
    private int tcpBufPos = 0;
    private int tcpBufLen = 0;

    private volatile boolean connected = false;
    private int maxData = MAX_PAYLOAD;
    private final AtomicInteger nextLocalId = new AtomicInteger(1);
    private final ConcurrentHashMap<Integer, StreamState> streams = new ConcurrentHashMap<>();
    private final Object writeLock = new Object();
    private final Object connectLock = new Object();
    private volatile boolean readerRunning = false;
    /** 每次建链自增：旧读线程发现自己不是当前代就立即退出，避免抢新连接的字节流 */
    private final AtomicInteger readerGeneration = new AtomicInteger(0);

    // 心跳线程
    private Thread heartbeatThread;
    private volatile boolean heartbeatRunning = false;

    // 统计信息
    private volatile long lastActivityTime = 0;
    private volatile int readerErrorCount = 0;

    // 诊断日志文件
    private PrintWriter diagWriter = null;
    private File diagFile = null;
    private final SimpleDateFormat timeFmt = new SimpleDateFormat("yyyy-MM-dd HH:mm:ss.SSS", Locale.getDefault());

    // 断开追踪：记录断开来源，用于识别 USB 周期性断开
    private volatile String lastDisconnectSource = "";
    private volatile long lastDisconnectTime = 0;
    private volatile int rapidCycleCount = 0;   // 短时间内断开-重连的次数
    /**
     * 最近一次 USB_DEVICE_ATTACHED 广播里带的设备。
     * 个别 ROM 上 getDeviceList() 会比广播慢一拍甚至为空，这时用它兜底。
     */
    private volatile UsbDevice attachDevice;
    private static final long RAPID_CYCLE_WINDOW = 60000; // 60秒窗口

    /** 切换到无线连接期间抑制USB自动重连，避免两条链路互相抢占 */
    public volatile boolean suppressAutoReconnect = false;

    /** 获取近期断开-重连循环次数 */
    public int getReconnectCount() { return rapidCycleCount; }

    public interface LogCallback { void onLog(String message); }
    private LogCallback logCallback;

    public interface ConnectionListener { void onConnectionLost(String reason); }
    private ConnectionListener connectionListener;

    public AdbManager(Context context) {
        this.context = context;
        this.usbManager = (UsbManager) context.getSystemService(Context.USB_SERVICE);
    }

    public void setLogCallback(LogCallback cb) { this.logCallback = cb; }
    public void setConnectionListener(ConnectionListener cl) { this.connectionListener = cl; }

    private void log(String msg) {
        if (logCallback != null) logCallback.onLog(msg);
        Log.d(TAG, msg);
        writeDiag("I", msg);
    }

    private void logDebug(String msg) {
        Log.d(TAG, msg);
        writeDiag("D", msg);
    }

    public boolean isTcp() { return useTcp; }

    // ==================== 诊断日志 ====================

    /** 初始化诊断日志文件（写入公共目录以便导出） */
    public void initDiagLog() {
        try {
            // 保存到外部存储的 Download 目录，方便用户导出
            File extDir = context.getExternalFilesDir(null);
            if (extDir == null) extDir = context.getFilesDir();
            diagFile = new File(extDir, "adb_diplay_log_" + new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.getDefault()).format(new Date()) + ".txt");
            diagWriter = new PrintWriter(new FileWriter(diagFile, true), true);
            diagWriter.println("==========================================");
            diagWriter.println("DiPlay ADB 诊断日志 - " + timeFmt.format(new Date()));
            diagWriter.println("设备型号: " + Build.MANUFACTURER + " " + Build.MODEL + " (Android " + Build.VERSION.RELEASE + ")");
            diagWriter.println("==========================================");
            diagWriter.flush();
            Log.d(TAG, "诊断日志文件: " + diagFile.getAbsolutePath());
        } catch (Exception e) {
            Log.e(TAG, "初始化诊断日志失败: " + e.getMessage());
        }
    }

    /** 关闭诊断日志 */
    public void closeDiagLog() {
        try {
            if (diagWriter != null) {
                diagWriter.println("--- 日志结束 " + timeFmt.format(new Date()) + " ---");
                diagWriter.close();
                diagWriter = null;
            }
        } catch (Exception ignored) {}
    }

    private void writeDiag(String level, String msg) {
        try {
            if (diagWriter != null) {
                diagWriter.println("[" + timeFmt.format(new Date()) + "] [" + level + "] " + msg);
            }
        } catch (Exception ignored) {}
    }

    /** 获取诊断日志文件路径（供 UI 提示用户） */
    public String getDiagLogPath() {
        return diagFile != null ? diagFile.getAbsolutePath() : null;
    }

    /** 分享前把缓冲区落盘，保证日志内容完整 */
    public void flushDiagLog() {
        try { if (diagWriter != null) diagWriter.flush(); } catch (Exception ignored) {}
    }

    // ==================== 设备发现 ====================

    public List<String> listDevices() {
        List<String> result = new ArrayList<>();
        for (UsbInfo info : scanUsbDevices()) if (info.hasAdb()) result.add(info.desc);
        return result;
    }

    private String formatDeviceDesc(UsbDevice device) {
        StringBuilder sb = new StringBuilder();
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                String productName = device.getProductName();
                if (productName != null && !productName.isEmpty()) {
                    sb.append(productName).append(" ");
                }
            }
        } catch (Throwable ignored) {
            // 未授权设备读产品名可能抛 SecurityException
        }
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                String serial = device.getSerialNumber();
                if (serial != null && !serial.isEmpty()) {
                    sb.append(serial);
                    return sb.toString();
                }
            }
        } catch (Throwable ignored) {
        }
        sb.append(device.getDeviceName());
        sb.append(String.format(" [%04X:%04X]", device.getVendorId(), device.getProductId()));
        return sb.toString();
    }

    // ==================== 连接管理 ====================

    public boolean connect() {
        synchronized (connectLock) {
            if (connected) return true;
            return connectUsbInternal();
        }
    }

    /**
     * USB 有线连接主流程。
     *
     * 双公头 + OTG 这种接法「有时能认、有时认不出」，原因通常在枚举和接口匹配上：
     * 车机是复合设备（MTP + 调试口），调试口可能不在第一个接口、也可能在第二个 configuration；
     * 手机刚插上时枚举还没稳定，openDevice 会返回 null。这里逐台、逐接口试，并且重新取设备句柄。
     */
    private boolean connectUsbInternal() {
        lastUsbError = "";
        useTcp = false;
        boolean isRapidCycle = rapidCycleCount >= 3;

        // 线材接触不良时设备可能要过一小会儿才枚举出来，先多扫几次
        List<UsbInfo> devices = new ArrayList<>();
        for (int attempt = 0; attempt < 3; attempt++) {
            devices = scanUsbDevices();
            if (!devices.isEmpty()) break;
            if (attempt < 2) sleep(400);
        }

        if (devices.isEmpty() && attachDevice != null) {
            // getDeviceList 还没同步，但插入广播已经把设备对象送来了
            try {
                UsbInfo fallback = describeDevice(attachDevice);
                if (fallback.hasAdb()) {
                    writeDiag("I", "系统列表为空，改用插入广播里的设备: " + fallback.desc);
                    devices.add(fallback);
                }
            } catch (Exception e) {
                writeDiag("W", "广播设备已失效: " + e.getMessage());
            }
        }

        if (devices.isEmpty()) {
            failUsb("未检测到 USB 设备：手机没有检测到任何外接设备。" + noDeviceHint());
            return false;
        }

        List<UsbInfo> adbDevices = new ArrayList<>();
        List<UsbInfo> otherDevices = new ArrayList<>();
        for (UsbInfo info : devices) {
            if (info.hasAdb()) adbDevices.add(info); else otherDevices.add(info);
        }

        // 接口识别靠的是 class/subclass 启发式，车机描述符乱报时会把真正的调试口
        // 判成「无 ADB 接口」。所以即使一个都没匹配上，也把其余设备拉去握手试一遍，
        // 握手成功就是能连，不成功再给结论。
        if (adbDevices.isEmpty()) {
            for (UsbInfo info : otherDevices) {
                adbDevices.add(info);
            }
        }

        if (adbDevices.isEmpty()) {
            failUsb("未检测到 USB 设备：手机没有检测到任何外接设备。" + noDeviceHint());
            return false;
        }

        String lastReason = "";
        for (UsbInfo info : adbDevices) {
            if (isRapidCycle) {
                logDebug("尝试连接 " + info.desc + " (周期 #" + rapidCycleCount + ")");
            } else {
                log("发现设备: " + info.desc);
            }
            String reason = connectDevice(info.device);
            if (reason == null) {
                connected = true;
                lastActivityTime = System.currentTimeMillis();
                readerErrorCount = 0;
                if (isRapidCycle) {
                    logDebug("静默重连成功 (周期 #" + rapidCycleCount + ")");
                } else {
                    log("USB ADB 连接成功！");
                }
                startReader();
                startHeartbeat();
                return true;
            }
            lastReason = reason;
            cleanupUsb();
        }

        // 都试过了还是不行：把接口信息列出来，方便判断是车机侧没开调试还是线的问题
        if (!otherDevices.isEmpty()) {
            StringBuilder sb = new StringBuilder();
            sb.append("连接失败：").append(lastReason).append('\n');
            sb.append("检测到 ").append(devices.size()).append(" 个 USB 设备，但没能连上 ADB：")
              .append("数据线是通的，问题多半在车机侧。")
              .append("请确认车机已开启 USB 调试，并在车机弹窗里选「传输文件」而不是「仅充电」。");
            for (UsbInfo info : devices) {
                sb.append("\n· ").append(info.desc)
                  .append(" [").append(String.format(Locale.US, "%04X:%04X", info.vendorId, info.productId))
                  .append("] 接口 ").append(info.ifaceSummary);
            }
            failUsb(sb.toString());
            return false;
        }
        failUsb("连接失败：" + lastReason);
        return false;
    }

    private void failUsb(String reason) {
        lastUsbError = reason;
        currentDevice = null;
        log(reason);
    }

    /** 最近一次 USB 连接失败的完整原因（可能多行） */
    public String getLastUsbError() { return lastUsbError; }

    /** 一行版失败原因，给 Toast 用 */
    public String getLastUsbErrorBrief() {
        String s = lastUsbError;
        if (s == null || s.trim().isEmpty()) return "";
        int i = s.indexOf('\n');
        return i > 0 ? s.substring(0, i) : s;
    }

    /** 一台设备都没枚举到时给排查建议 */
    private String noDeviceHint() {
        StringBuilder sb = new StringBuilder();
        if (!context.getPackageManager().hasSystemFeature(PackageManager.FEATURE_USB_HOST)) {
            sb.append("\n· 这台手机不支持 USB 主机模式，不能当主机去连车机");
        }
        sb.append("\n· 请检查：①数据线能传数据（很多双公头线只能充电）")
          .append(" ②手机的 OTG/OTG 连接开关已打开")
          .append(" ③换一个 OTG 转接头，或换车机上的另一个 USB 口");
        return sb.toString();
    }

    /** 尝试连接一台设备上的 ADB 接口：成功返回 null，失败返回原因 */
    private String connectDevice(UsbDevice raw) {
        UsbDevice device = refreshDevice(raw);
        // 广播里的设备对象在 getDeviceList 未同步时也能直接 open，先继续试
        if (device == null) device = raw;

        List<IfacePick> picks = rankAdbInterfaces(device);
        // 匹配不到接口时不能直接放弃：车机描述符乱报很常见，
        // 改成把「有批量端点」的接口全部拉去握手试一遍，能连上就是能连。
        boolean blindTry = picks.isEmpty();
        if (blindTry) picks = candidateInterfaces(device);

        if (!usbManager.hasPermission(device)) {
            log("请求USB权限...");
            if (!requestPermission(usbManager, device)) {
                return "USB 权限被拒绝或被系统拦截（请留意手机/车机上的授权弹窗）";
            }
            // 授权后系统会把设备重新枚举，旧的 UsbInterface 全部作废，
            // 这里多等一会儿让新枚举稳定，再重新取设备与接口
            sleep(600);
            device = refreshDevice(device);
            if (device == null) {
                // 刷新不到就再等一轮，插拔抖动下新列表可能慢半拍
                sleep(800);
                device = refreshDevice(device);
            }
            if (device == null) return "授权后设备重新连接（请再试一次）";
            picks = rankAdbInterfaces(device);
            if (picks.isEmpty()) picks = candidateInterfaces(device);
            if (picks.isEmpty()) return "授权后 ADB 接口消失";
        }
        if (picks.isEmpty()) return "没找到可用的 USB 接口";

        String lastReason = "接口声明失败";
        for (IfacePick pick : picks) {
            cleanupUsb();
            UsbDeviceConnection conn = openDeviceWithRetry(device);
            if (conn == null) {
                lastReason = "无法打开 USB 设备（被系统占用或线材接触不良）";
                break;
            }
            connection = conn;
            currentDevice = device;
            try {
                if (pick.config != null) {
                    // 调试口在第二个 configuration：先切配置再声明接口
                    writeDiag("I", "切换 USB configuration: " + pick.config.getId());
                    conn.setConfiguration(pick.config);
                    sleep(150);
                }
                boolean claimed = conn.claimInterface(pick.iface, true);
                if (!claimed) claimed = conn.claimInterface(pick.iface, false);
                if (!claimed) {
                    lastReason = "接口声明失败（可能被其它程序占用）";
                    continue;
                }

                UsbEndpoint in = null, out = null;
                for (int i = 0; i < pick.iface.getEndpointCount(); i++) {
                    UsbEndpoint ep = pick.iface.getEndpoint(i);
                    if (ep.getType() != UsbConstants.USB_ENDPOINT_XFER_BULK) continue;
                    if (ep.getDirection() == UsbConstants.USB_DIR_IN) { if (in == null) in = ep; }
                    else { if (out == null) out = ep; }
                }
                if (in == null || out == null) {
                    // 个别车机端点类型报得不规范，退化成任取两个方向的端点
                    in = null; out = null;
                    for (int i = 0; i < pick.iface.getEndpointCount(); i++) {
                        UsbEndpoint ep = pick.iface.getEndpoint(i);
                        if (ep.getDirection() == UsbConstants.USB_DIR_IN) in = ep; else out = ep;
                    }
                }
                if (in == null || out == null) {
                    lastReason = "端点查找失败";
                    continue;
                }
                epIn = in; epOut = out;

                performHandshake();
                return null;   // 成功
            } catch (Exception e) {
                lastReason = "握手失败：" + e.getMessage();
                writeDiag("W", "接口 " + pick.iface.getId() + " 握手失败: " + e.getMessage());
                epIn = null; epOut = null;
            }
        }
        if (blindTry) {
            return lastReason + "（已盲试所有批量接口，接口特征与常见 ADB 调试口都不符，"
                    + "请确认车机已开启 USB 调试）";
        }
        return lastReason;
    }

    /** 重新从 UsbManager 取一次设备句柄：插拔抖动后旧对象会失效，openDevice 会返回 null */
    private UsbDevice refreshDevice(UsbDevice old) {
        if (usbManager == null || old == null) return null;
        java.util.Map<String, UsbDevice> list = usbManager.getDeviceList();
        if (list == null || list.isEmpty()) return null;
        // 1) 设备名完全一致：最可靠
        UsbDevice byName = list.get(old.getDeviceName());
        if (byName != null) return byName;
        // 2) VID/PID 一致：重枚举后设备名可能变了（/dev/bus/usb/001/002 → 003）
        UsbDevice byVidPid = null;
        for (UsbDevice d : list.values()) {
            if (d.getVendorId() == old.getVendorId() && d.getProductId() == old.getProductId()) {
                // 序列号也一致时优先用它
                try {
                    String a = d.getSerialNumber(), b = old.getSerialNumber();
                    if (a != null && a.equals(b)) return d;
                } catch (Throwable ignored) {
                }
                if (byVidPid == null) byVidPid = d;
            }
        }
        return byVidPid;
    }

    /** openDevice 在刚插入/刚授权时会短暂失败，重试几次再放弃 */
    private UsbDeviceConnection openDeviceWithRetry(UsbDevice device) {
        for (int i = 0; i < 3; i++) {
            try {
                UsbDeviceConnection c = usbManager.openDevice(device);
                if (c != null) return c;
            } catch (Exception e) {
                writeDiag("W", "openDevice 异常: " + e.getMessage());
            }
            sleep(i == 0 ? 250 : 500);
            UsbDevice fresh = refreshDevice(device);
            if (fresh != null) device = fresh;
        }
        return null;
    }

    public boolean connectTcp(String ip, int port) {
        synchronized (connectLock) {
            if (connected) { log("请先断开当前连接"); return false; }
            log("正在连接 " + ip + ":" + port + " ...");
            try {
                tcpSocket = new Socket();
                tcpSocket.connect(new InetSocketAddress(ip, port), TCP_CONNECT_TIMEOUT);
                tcpSocket.setSoTimeout(TCP_TIMEOUT);
                tcpIn = tcpSocket.getInputStream();
                tcpOut = tcpSocket.getOutputStream();
                useTcp = true;
                performHandshake();
                connected = true;
                lastActivityTime = System.currentTimeMillis();
                readerErrorCount = 0;
                log("WiFi ADB连接成功！");
                startReader();
                startHeartbeat();
                return true;
            } catch (Exception e) {
                log("WiFi连接失败: " + describeSocketError(e));
                closeTcp();
                useTcp = false;
                return false;
            }
        }
    }

    /**
     * 反复尝试连无线 ADB：车机刚重启 adbd 时端口还没监听，需要等它起来。
     */
    public boolean connectTcpWithRetry(String ip, int port, int attempts, long gapMs) {
        for (int i = 1; i <= attempts; i++) {
            if (connectTcp(ip, port)) return true;
            if (i < attempts) {
                try { Thread.sleep(gapMs); } catch (InterruptedException e) { Thread.currentThread().interrupt(); break; }
            }
        }
        return false;
    }

    /** 把底层网络异常翻译成用户能看懂的提示 */
    private String describeSocketError(Exception e) {
        if (e instanceof java.net.ConnectException) {
            return "目标拒绝连接（车机无线调试端口未开放，请确认已开启无线ADB）";
        }
        if (e instanceof java.net.SocketTimeoutException) {
            return "连接超时（IP 或端口不正确，或与车机不在同一局域网）";
        }
        if (e instanceof java.net.NoRouteToHostException) {
            return "网络不可达（请确认手机已连上与车机相同的 WiFi）";
        }
        if (e instanceof java.net.UnknownHostException) {
            return "主机名无法解析";
        }
        String msg = e.getMessage();
        return (msg == null || msg.isEmpty()) ? e.getClass().getSimpleName() : msg;
    }

    public void disconnect() {
        disconnect("manual");
    }

    public void disconnect(String source) {
        synchronized (connectLock) {
            boolean wasConnected = connected;
            readerRunning = false;
            connected = false;
            heartbeatRunning = false;
            // 记录断开来源和时间
            lastDisconnectSource = source;
            long now = System.currentTimeMillis();
            long gap = now - lastDisconnectTime;
            // 如果在 60 秒内多次断开，说明是周期性断开
            if (wasConnected && gap < RAPID_CYCLE_WINDOW && !"manual".equals(source)) {
                rapidCycleCount++;
                writeDiag("W", "快速断开-重连循环 #" + rapidCycleCount
                        + " (source=" + source + ", gap=" + gap + "ms)");
            } else if (!"manual".equals(source)) {
                rapidCycleCount = 1;
            }
            lastDisconnectTime = now;
            // 唤醒所有等待中的 stream
            for (StreamState ss : streams.values()) {
                ss.openLatch.countDown();
                ss.writeLatch.countDown();
                ss.closeLatch.countDown();
            }
            streams.clear();
            // 停止心跳
            if (heartbeatThread != null) {
                heartbeatThread.interrupt();
                heartbeatThread = null;
            }
            closeTcp();
            cleanupUsb();
            useTcp = false;
            currentDevice = null;
            writeDiag("I", "disconnect() called from=" + source
                    + ", wasConnected=" + wasConnected + ", rapidCycle=" + rapidCycleCount);
        }
    }

    public boolean isConnected() { return connected; }

    private void cleanupUsb() {
        if (connection != null) { try { connection.close(); } catch (Exception ignored) {} connection = null; }
        epIn = null; epOut = null;
    }

    private void closeTcp() {
        try { if (tcpIn != null) tcpIn.close(); } catch (Exception ignored) {}
        try { if (tcpOut != null) tcpOut.close(); } catch (Exception ignored) {}
        try { if (tcpSocket != null) tcpSocket.close(); } catch (Exception ignored) {}
        tcpIn = null; tcpOut = null; tcpSocket = null;
        tcpBufPos = 0; tcpBufLen = 0;
    }

    // ==================== 心跳保活 ====================

    private void startHeartbeat() {
        heartbeatRunning = true;
        heartbeatThread = new Thread(() -> {
            while (heartbeatRunning && connected) {
                try {
                    Thread.sleep(HEARTBEAT_INTERVAL);
                    if (!connected || !heartbeatRunning) break;

                    long idle = System.currentTimeMillis() - lastActivityTime;
                    if (idle >= HEARTBEAT_INTERVAL) {
                        // 发送 CNXN 作为心跳 — 标准 ADB 客户端就是这么做的
                        logDebug("发送心跳 (空闲 " + idle + "ms)");
                        sendHeartbeat();
                    }
                } catch (InterruptedException e) {
                    break;
                } catch (Exception e) {
                    logDebug("心跳发送失败: " + e.getMessage());
                    // 心跳失败可能意味着连接已断
                    if (connected) {
                        log("心跳检测异常，尝试重连...");
                        tryAutoReconnect();
                    }
                    break;
                }
            }
            logDebug("心跳线程退出");
        }, "AdbHeartbeat");
        heartbeatThread.setDaemon(true);
        heartbeatThread.start();
    }

    private void sendHeartbeat() throws Exception {
        // 发送一个轻量级 CNXN 包作为心跳
        String bannerStr = "host::features=shell_v2,cmd\0";
        byte[] banner = bannerStr.getBytes("UTF-8");
        sendMessage(A_CNXN, A_VERSION, MAX_PAYLOAD, banner);
        lastActivityTime = System.currentTimeMillis();
    }

    private void tryAutoReconnect() {
        if (useTcp) return; // TCP 不自动重连
        if (suppressAutoReconnect) {
            logDebug("已抑制自动重连（正在切换无线连接）");
            return;
        }
        synchronized (connectLock) {
            if (!connected) return; // 已经被 disconnect 处理了
            log("连接丢失，正在尝试自动重连...");
            // 先清理
            readerRunning = false;
            heartbeatRunning = false;
            connected = false;
            for (StreamState ss : streams.values()) {
                ss.openLatch.countDown();
                ss.writeLatch.countDown();
                ss.closeLatch.countDown();
            }
            streams.clear();
            cleanupUsb();

            // 等待一小段时间让设备稳定（双公头线重新枚举比标准线慢）
            sleep(1200);

            if (connectUsbInternal()) {
                log("自动重连成功！");
            } else {
                log("自动重连失败：" + getLastUsbErrorBrief());
            }
        }
    }

    // ==================== 高层操作 ====================

    // 长安车机定制shell需要密码认证（电脑版通过stdin管道自动输入 adb36987）
    private static final String SHELL_PASSWORD = "adb36987\n";

    /** 实际使用的密码，界面上可改回默认 */
    private volatile String shellPassword = SHELL_PASSWORD;

    /** 覆盖车机 shell 密码；传空或 null 表示恢复默认 */
    public void setShellPassword(String password) {
        if (password == null || password.trim().isEmpty()) {
            shellPassword = SHELL_PASSWORD;
        } else {
            shellPassword = password.trim() + "\n";
        }
    }

    /** 当前是否使用的是内置默认密码 */
    public boolean isDefaultShellPassword() {
        return SHELL_PASSWORD.equals(shellPassword);
    }

    /** 已连接设备的名称；未连接返回空串 */
    public String currentDeviceName() {
        if (currentDevice == null) return "";
        return formatDeviceDesc(currentDevice);
    }

    private static final int DEFAULT_SHELL_TIMEOUT = 30;
    private static final int INSTALL_TIMEOUT = 180;

    public String shell(String command) {
        return shell(command, DEFAULT_SHELL_TIMEOUT);
    }

    /** timeoutSeconds：等待车机回执的秒数；超时后返回已有输出，可能不完整 */
    public String shell(String command, int timeoutSeconds) {
        if (!connected) {
            // 如果在快速断开循环中，尝试静默重连
            if (rapidCycleCount >= 3) {
                logDebug("shell() 调用时未连接，尝试静默重连...");
                if (!connect()) return "未连接，请等待设备稳定";
            } else {
                return "未连接";
            }
        }
        try {
            return execShell(command, timeoutSeconds);
        } catch (Exception e) {
            // 命令执行失败，可能是连接断了，尝试重连一次
            logDebug("shell 命令失败: " + e.getMessage() + ", 尝试重连...");
            if (connect()) {
                try {
                    return execShell(command, timeoutSeconds);
                } catch (Exception e2) {
                    return "执行异常(重连后): " + e2.getMessage();
                }
            }
            return "执行异常: " + e.getMessage() + " (连接不稳定)";
        }
    }

    /** 执行shell命令：打开流后自动写入车机密码，再等待命令输出 */
    private String execShell(String command, int timeoutSeconds) throws Exception {
        StreamState ss = openStream("shell:" + command);
        try {
            // 车机shell执行前要求输入密码，与电脑版 input='adb36987\n' 行为一致
            syncWrite(ss, shellPassword.getBytes("UTF-8"));
            logDebug("已自动输入车机shell密码");
            if (!ss.closeLatch.await(timeoutSeconds, TimeUnit.SECONDS)) {
                log("命令超时（" + timeoutSeconds + "秒），输出可能不完整: " + command);
            }
            String output = ss.output.toString("UTF-8");
            return cleanShellOutput(output);
        } finally {
            streams.remove(ss.localId);
        }
    }

    /** 过滤密码提示行，只保留命令实际输出 */
    private String cleanShellOutput(String output) {
        if (output == null || output.isEmpty()) return "命令已执行";
        StringBuilder sb = new StringBuilder();
        for (String line : output.split("\n")) {
            String lower = line.toLowerCase();
            if (lower.contains("password") || line.contains("密码")) continue;
            sb.append(line).append("\n");
        }
        String result = sb.toString().trim();
        if (result.isEmpty()) return "命令已执行";
        String pwd = shellPassword == null ? "" : shellPassword.trim();
        return pwd.isEmpty() ? result : result.replace(pwd, "******");
    }

    /**
     * 推送一个文件到车机。
     *
     * <p>踩过的坑：这台车（定制 adbd）的 USB 连接**空闲十几秒就会被丢掉**，
     * 而本地 connected 标志仍停在 true —— 直接开 sync 流推送会卡在第一个
     * 消息头（bulkTransfer 返回 -1，报「发送消息头失败」）。
     * 车机商店版 / iOS 版早就为此加了「push 前重建干净连接 + 失败重试」，
     * 手机版这次补上：推送前探活，探活不过就重建连接；推失败再重建重试一次。
     */
    public boolean pushFile(String localPath, String remotePath, int mode) {
        if (!connected && !renewConnection()) {
            log("推送失败: 未连接车机");
            return false;
        }
        // 这台车（定制 adbd）空闲十几秒就会把 USB 连接丢掉，而本地 connected 标志还停在 true，
        // 接着开 sync 流推送就会卡在第一个消息头（bulkTransfer 返回 -1）。
        // 推送前若已空闲超过阈值，先重建一条干净连接。
        long idle = System.currentTimeMillis() - lastActivityTime;
        if (idle > PUSH_IDLE_REBUILD_MS) {
            log("连接已空闲 " + (idle / 1000) + " 秒，车机可能已丢弃该连接，先重建…");
            if (!renewConnection()) {
                log("推送失败: 重建连接失败");
                return false;
            }
        }
        for (int attempt = 1; attempt <= 2; attempt++) {
            if (attempt > 1) {
                log("推送中断，正在重建连接后重试（第 " + attempt + " 次）…");
                if (!renewConnection()) {
                    log("推送失败: 重连失败");
                    return false;
                }
                sleepQuiet(400L * attempt);
            }
            try {
                if (pushFileOnce(localPath, remotePath, mode)) return true;
            } catch (Exception e) {
                log("推送中断: " + e.getMessage());
            }
        }
        log("推送失败: 重试后仍未成功（若车机 adbd 只支持 shell 不支持 sync，需改走 shell 通道）");
        return false;
    }

    /** 重建一条干净连接，不复用已经半死的旧连接 */
    private boolean renewConnection() {
        log("正在重建连接…");
        disconnect("push-renew");
        sleepQuiet(300);
        return connect();
    }

    private void sleepQuiet(long ms) {
        try { Thread.sleep(ms); } catch (InterruptedException ignored) { }
    }

    /** 真正执行一次 sync push，失败抛异常，由外层决定是否重建连接重试 */
    private boolean pushFileOnce(String localPath, String remotePath, int mode) throws Exception {
        StreamState ss = openStream("sync:");

        String sendHeader = remotePath + "," + Integer.toString(mode, 8);
        byte[] hdrBytes = sendHeader.getBytes("UTF-8");
        ByteBuffer sendCmd = ByteBuffer.allocate(8).order(ByteOrder.LITTLE_ENDIAN);
        sendCmd.putInt(SYNC_SEND); sendCmd.putInt(hdrBytes.length);
        syncWrite(ss, concat(sendCmd.array(), hdrBytes));

        File file = new File(localPath);
        long total = file.length(), sent = 0;
        try (FileInputStream fis = new FileInputStream(file)) {
            byte[] buf = new byte[SYNC_DATA_SIZE]; int read;
            while ((read = fis.read(buf)) > 0) {
                ByteBuffer dataCmd = ByteBuffer.allocate(8).order(ByteOrder.LITTLE_ENDIAN);
                dataCmd.putInt(SYNC_DATA); dataCmd.putInt(read);
                byte[] chunk = new byte[read];
                System.arraycopy(buf, 0, chunk, 0, read);
                syncWrite(ss, concat(dataCmd.array(), chunk));
                sent += read;
                int pct = (int)(sent * 100 / total);
                if (pct % 20 == 0) log("传输进度: " + pct + "%");
            }
        }

        ByteBuffer doneCmd = ByteBuffer.allocate(8).order(ByteOrder.LITTLE_ENDIAN);
        doneCmd.putInt(SYNC_DONE); doneCmd.putInt((int)(System.currentTimeMillis() / 1000));
        syncWrite(ss, doneCmd.array());
        Thread.sleep(500);
        closeStream(ss);
        log("文件推送完成: " + remotePath);
        return true;
    }

    public boolean installApk(String localPath, String remoteName, String pkg) {
        String remotePath = "/storage/emulated/0/" + remoteName;
        log("推送安装包到车机: " + remotePath);
        if (!pushFile(localPath, remotePath, 0644)) { log("推送失败"); return false; }
        log("安装应用...");
        String out = shell("pm install -r -d -t " + remotePath, INSTALL_TIMEOUT);
        log("pm install 输出: " + out.trim());

        boolean ok;
        if (out.contains("Success")) {
            ok = true;
        } else if (out.contains("Failure") || out.contains("INSTALL_FAILED") || out.contains("Error")
                || out.contains("未连接") || out.contains("执行异常")) {
            ok = false;
        } else {
            // 没有明确回执（输出为空或被超时截断）：以车机上是否真的装上为准
            ok = isPackageInstalled(pkg);
            log(ok ? "pm install 未返回明确结果，已通过车机校验确认安装成功"
                   : "pm install 未返回明确结果，车机上未找到该应用");
        }

        removeRemoteFile(remotePath);
        return ok;
    }

    /** 车机上是否已安装指定包 */
    public boolean isPackageInstalled(String pkg) {
        if (pkg == null || pkg.isEmpty()) return false;
        String out = shell("pm path " + pkg);
        return out != null && out.contains("package:");
    }

    /** 删除推送到车机的临时安装包，并校验是否真的删掉 */
    private void removeRemoteFile(String remotePath) {
        shell("rm -f " + remotePath);
        String check = shell("ls " + remotePath);
        if (isMissing(check)) {
            log("已删除车机临时文件: " + remotePath);
            return;
        }
        if (isNoReceipt(check)) {
            log("已下发删除命令，未取得车机回执，请确认是否已清理: " + remotePath);
            return;
        }
        shell("rm -f " + remotePath);
        if (isMissing(shell("ls " + remotePath))) {
            log("已删除车机临时文件: " + remotePath);
        } else {
            log("车机临时文件删除失败，请手动删除: " + remotePath);
        }
    }

    private boolean isMissing(String out) {
        return out != null && (out.contains("No such file") || out.contains("not found")
                || out.contains("cannot access"));
    }

    private boolean isNoReceipt(String out) {
        return out == null || out.trim().isEmpty() || "命令已执行".equals(out.trim());
    }

    /** 按顺序尝试多条启动命令，第一条成功即返回（与电脑版 hide_output 行为一致）。 */
    public boolean startApp(String[] commands) {
        for (String cmd : commands) {
            if (isStartSuccess(shell(cmd))) return true;
        }
        return false;
    }

    private boolean isStartSuccess(String result) {
        if (result == null) return false;
        String r = result.trim();
        if (r.isEmpty() || r.equals("命令已执行")) return false;
        if (r.contains("未连接") || r.contains("执行异常") || r.contains("超时")) return false;
        return !r.contains("Error") && !r.contains("Exception")
                && !r.contains("No activities found") && !r.contains("does not exist")
                && !r.contains("Failure") && !r.contains("失败");
    }

    // ==================== 交互式终端 ====================

    /**
     * 交互式 shell 会话：保持同一条流，命令连续下发、输出增量读取。
     * 车机定制 shell 若不支持交互，调用方需降级为单次命令模式。
     */
    public final class ShellSession {
        private final StreamState ss;
        private int readPos = 0;

        ShellSession(StreamState ss) { this.ss = ss; }

        /** 读取自上次调用以来到达的输出 */
        public synchronized String readNew() {
            if (ss.output.size() <= readPos) return "";
            byte[] all = ss.output.toByteArray();
            if (all.length <= readPos) return "";
            String text;
            try {
                text = new String(all, readPos, all.length - readPos, "UTF-8");
            } catch (Exception e) {
                return "";
            }
            readPos = all.length;
            // 交互shell会回显输入的密码，这里做屏蔽
            return text.replace(shellPassword.trim(), "******");
        }

        public boolean isClosed() {
            return ss.closeLatch.getCount() == 0 || !connected;
        }
    }

    /** 打开交互式 shell（不关闭，命令持续下发） */
    public ShellSession openInteractiveShell() throws Exception {
        if (!connected) throw new Exception("未连接");
        StreamState ss = openStream("shell:");
        try {
            syncWrite(ss, shellPassword.getBytes("UTF-8"));
            logDebug("交互终端：已发送车机shell密码");
            return new ShellSession(ss);
        } catch (Exception e) {
            closeStream(ss);
            throw e;
        }
    }

    /** 向交互式会话写入一行命令 */
    public void sendInteractive(ShellSession session, String command) throws Exception {
        syncWrite(session.ss, (command + "\n").getBytes("UTF-8"));
    }

    public void closeInteractive(ShellSession session) {
        try { closeStream(session.ss); } catch (Exception ignored) {}
    }

    // ==================== 无线ADB ====================

    public static final class WifiAdbResult {
        /** 已通过 ADB CNXN 握手验证的车机 IP */
        public String ip = "";
        /** 车机所有候选 IP（有的车机同时有 wlan0 和有线地址） */
        public final List<String> ips = new ArrayList<>();
        public int port = 5555;
        public boolean portSet = false;
        /** true 表示走的是 adb 协议 tcpip 服务（不需要 root） */
        public boolean fromTcpip = false;
        /** 命中的开启路径 */
        public String method = "";
        /** 完整诊断日志，便于区分「车机禁用 TCP 模式」与「网络不通」 */
        public String detail = "";
        public String message = "";
    }

    /**
     * 一键开启无线 ADB。
     *
     * 成功判据不是命令回执文案，而是对候选 IP 发起真正的 ADB CNXN 握手，
     * 收到 device: Banner 才算端口真的在监听 adbd。每条会重启 adbd 的路径
     * 执行后都先探测端口，失败则恢复 USB 会话再走下一条路径。
     */
    public WifiAdbResult enableWifiAdb(int port) {
        WifiAdbResult r = new WifiAdbResult();
        r.port = port;
        StringBuilder trace = new StringBuilder();
        if (!connected) {
            r.message = "未连接设备，请先用USB连接车机";
            return r;
        }

        // 0. 能力探测：shell 身份、系统版本、当前端口配置
        String id = shell("id", 5);
        boolean root = id != null && id.contains("uid=0");
        trace.append("shell 身份: ").append(oneLine(id)).append('\n');
        trace.append("SDK: ").append(oneLine(shell("getprop ro.build.version.sdk", 5)))
                .append("  ro.debuggable=").append(oneLine(shell("getprop ro.debuggable", 5)))
                .append("  service.adb.tcp.port=").append(oneLine(shell("getprop service.adb.tcp.port", 5)))
                .append("  persist.adb.tcp.port=").append(oneLine(shell("getprop persist.adb.tcp.port", 5)))
                .append('\n');

        // 1. 尝试 ADB 原生 root 服务（不依赖车机是否带 su）
        if (!root) {
            String res = openServiceRaw("root:");
            trace.append("adb root 服务: ").append(res).append('\n');
            if ("OKAY".equals(res)) {
                waitUsbReconnect(8, trace);
                id = shell("id", 5);
                root = id != null && id.contains("uid=0");
                trace.append("adb root 后身份: ").append(oneLine(id)).append('\n');
            }
        }
        // 2. 尝试 su 兜底
        boolean su = false;
        if (!root) {
            String sid = shell("su -c id 2>&1", 8);
            su = sid != null && sid.contains("uid=0");
            trace.append("su 可用性: ").append(su).append('\n');
        }

        // 3. 在 USB 还在时采集车机所有网卡 IP
        r.ips.addAll(queryDeviceIps());
        trace.append("候选 IP: ").append(r.ips).append('\n');
        if (r.ips.isEmpty()) {
            r.message = "车机未获取到局域网 IP，请先让车机连 WiFi 或手机热点\n" + trace;
            r.detail = trace.toString();
            return r;
        }

        // 4. 路径一：ADB 协议 tcpip:<port>（adbd 自身改端口，不依赖 shell 权限）
        String ip = tryTcpipService(port, r.ips, trace);
        if (ip != null) return finishOk(r, ip, port, "adb tcpip 服务", true, trace);

        // 5. 路径二：shell setprop service.adb.tcp.port + ctl.restart adbd
        ip = trySetprop(port, r.ips, trace);
        if (ip != null) return finishOk(r, ip, port, "setprop + ctl.restart adbd", false, trace);

        // 6. 路径三：Android 11+ 开发者选项开关，然后重试前两条
        if (tryEnableDeveloperOptions(trace)) {
            ip = tryTcpipService(port, r.ips, trace);
            if (ip != null) return finishOk(r, ip, port, "无线调试开关 + adb tcpip", true, trace);
            ip = trySetprop(port, r.ips, trace);
            if (ip != null) return finishOk(r, ip, port, "无线调试开关 + setprop", false, trace);
        }

        // 7. 路径四：有 root/su 权限时写 persist 属性（跨重启生效）
        if (root || su) {
            String cmd = "setprop persist.adb.tcp.port " + port;
            trace.append("执行(高权限): ").append(cmd).append('\n');
            shell(asRoot(cmd, su), 10);
            restartAdbd(trace);
            sleepQuiet(2000);
            ip = findAdbHost(r.ips, port, trace);
            if (ip != null) return finishOk(r, ip, port, "persist.adb.tcp.port(高权限)", false, trace);
            waitUsbReconnect(8, trace);
        }

        // 8. 路径五：备用端口（部分车机/路由器占用或保留 5555）
        for (int alt : new int[]{5556, 5554, 5577}) {
            if (alt == port) continue;
            ip = tryTcpipService(alt, r.ips, trace);
            if (ip != null) return finishOk(r, ip, alt, "adb tcpip 备用端口 " + alt, true, trace);
            ip = trySetprop(alt, r.ips, trace);
            if (ip != null) return finishOk(r, ip, alt, "setprop 备用端口 " + alt, false, trace);
        }

        r.message = "所有路径均未成功，详见诊断日志：\n" + trace;
        r.detail = trace.toString();
        return r;
    }

    private WifiAdbResult finishOk(WifiAdbResult r, String ip, int port,
                                   String method, boolean fromTcpip, StringBuilder trace) {
        r.ip = ip;
        r.port = port;
        r.portSet = true;
        r.fromTcpip = fromTcpip;
        r.method = method;
        trace.append("命中路径: ").append(method)
                .append("  地址: ").append(ip).append(':').append(port).append('\n');
        r.detail = trace.toString();
        r.message = "已通过 " + method + " 开启无线 ADB：" + ip + ":" + port;
        return r;
    }

    /** 路径一：发 ADB OPEN "tcpip:<port>"，不看回执，靠 CNXN 握手验证 */
    private String tryTcpipService(int port, List<String> ips, StringBuilder trace) {
        trace.append("尝试 adb tcpip 服务，端口 ").append(port).append('\n');
        String res = openServiceRaw("tcpip:" + port);
        trace.append("tcpip 服务返回: ").append(res).append('\n');
        if ("FAIL".equals(res)) {
            waitUsbReconnect(3, trace);
            return null;
        }
        sleepQuiet(1600);
        String ip = findAdbHost(ips, port, trace);
        if (ip != null) return ip;
        waitUsbReconnect(8, trace);
        return null;
    }

    /** 路径二：setprop + 一次性重启 adbd */
    private String trySetprop(int port, List<String> ips, StringBuilder trace) {
        String cmd = "setprop service.adb.tcp.port " + port;
        String out = shell(cmd, 10);
        trace.append(cmd).append(" => ").append(oneLine(out)).append('\n');
        if (isDenied(out)) {
            trace.append("shell 域无权限设置该属性，跳过\n");
            return null;
        }
        restartAdbd(trace);
        sleepQuiet(1800);
        String ip = findAdbHost(ips, port, trace);
        if (ip != null) return ip;
        waitUsbReconnect(8, trace);
        return null;
    }

    /** 路径三：Android 11+ 开发者选项里的 USB 调试 / 无线调试开关 */
    private boolean tryEnableDeveloperOptions(StringBuilder trace) {
        trace.append("尝试打开开发者选项中的 USB 调试 / 无线调试开关\n");
        shell("settings put global adb_enabled 1", 6);
        shell("settings put secure adb_wireless_enabled 1", 6);
        shell("settings put secure adb_wireless_no_prompt 1", 6);
        String check = shell("settings get secure adb_wireless_enabled", 6);
        trace.append("adb_wireless_enabled=").append(oneLine(check)).append('\n');
        return !"null".equalsIgnoreCase(oneLine(check)) && !isDenied(check);
    }

    /**
     * 用一条 ctl.restart 完成重启，避免 "stop adbd; start adbd"
     * 第一条命令就把执行它的 shell 一起杀死、第二条发不出去的问题。
     */
    private void restartAdbd(StringBuilder trace) {
        trace.append("重启 adbd (setprop ctl.restart adbd)\n");
        String out = shell("setprop ctl.restart adbd", 3);
        if (isDenied(out)) {
            // 老 init 不支持 ctl.restart 时后台兜底
            execShellDetached("(stop adbd; start adbd) >/dev/null 2>&1 &");
            trace.append("ctl.restart 不可用，改用后台 stop/start 兜底\n");
        }
    }

    /** 发 ADB OPEN 服务，返回 OKAY / FAIL / ERR */
    private String openServiceRaw(String service) {
        StreamState ss = null;
        try {
            ss = openStream(service);
            return ss.remoteId == 0 ? "FAIL" : "OKAY";
        } catch (Exception e) {
            return "ERR:" + e.getMessage();
        } finally {
            if (ss != null) streams.remove(ss.localId);
        }
    }

    private static String asRoot(String cmd, boolean useSu) {
        if (!useSu) return cmd;
        return "su -c '" + cmd.replace("'", "'\\''") + "' 2>&1";
    }

    private static boolean isDenied(String s) {
        if (s == null) return true;
        String l = s.toLowerCase(Locale.ROOT);
        for (String k : new String[]{
                "permission denied", "denied", "not found", "no such",
                "failed", "permission denial", "read-only", "operation not permitted"
        }) {
            if (l.contains(k)) return true;
        }
        return false;
    }

    private static String oneLine(String s) {
        if (s == null) return "";
        String t = s.trim().replace("\r", " ").replace("\n", " ");
        return t.length() > 160 ? t.substring(0, 160) + "..." : t;
    }

    // ------------------------------------------------------------------
    // 验证：真正的 ADB CNXN 握手，而非只看端口能否 TCP 连上
    // ------------------------------------------------------------------
    private String findAdbHost(List<String> ips, int port, StringBuilder trace) {
        for (String ip : ips) {
            if (probeAdbCnxn(ip, port, 900)) {
                trace.append("验证成功: ").append(ip).append(':').append(port)
                        .append(" 响应 ADB CNXN\n");
                return ip;
            }
        }
        trace.append("端口 ").append(port).append(" 未检测到 adbd 监听\n");
        return null;
    }

    /**
     * 发送 ADB CNXN 包，确认对端确实是 adbd（device:* 回执），
     * 避免把路由器/其它占用 5555 的服务误判成无线 ADB。
     */
    private boolean probeAdbCnxn(String ip, int port, int timeoutMs) {
        Socket socket = null;
        try {
            socket = new Socket();
            socket.connect(new InetSocketAddress(ip, port), timeoutMs);
            socket.setSoTimeout(timeoutMs);
            InputStream in = socket.getInputStream();
            OutputStream out = socket.getOutputStream();
            byte[] banner = "host::features=shell_v2,cmd\0".getBytes("UTF-8");
            out.write(buildHeader(A_CNXN, A_VERSION, MAX_PAYLOAD, banner.length, checksumOf(banner)));
            out.write(banner);
            out.flush();

            byte[] hdr = readFully(in, 24, timeoutMs);
            if (hdr == null) return false;
            int cmd = getInt(hdr, 0), magic = getInt(hdr, 8), dLen = getInt(hdr, 12);
            if (cmd != A_CNXN || magic != 0x487454ff || dLen < 0 || dLen > MAX_PAYLOAD) return false;
            byte[] data = dLen > 0 ? readFully(in, dLen, timeoutMs) : new byte[0];
            return data != null && new String(data, "UTF-8").startsWith("device:");
        } catch (Throwable t) {
            return false;
        } finally {
            try { if (socket != null) socket.close(); } catch (Exception ignored) {}
        }
    }

    /** 读取车机无线网卡的IPv4地址，取不到时返回空串 */
    public String queryDeviceIp() {
        List<String> all = queryDeviceIps();
        return all.isEmpty() ? "" : all.get(0);
    }

    /**
     * 读取车机所有可能的 IPv4 地址，默认出口 src 优先级最高。
     * 覆盖 wlan0/eth0、默认路由 src、全网卡 ip addr / ifconfig，不再提前 break。
     */
    public List<String> queryDeviceIps() {
        Pattern ipPattern = Pattern.compile("\\b(\\d{1,3}(?:\\.\\d{1,3}){3})\\b");
        Pattern srcPattern = Pattern.compile("src\\s+(\\d{1,3}(?:\\.\\d{1,3}){3})");
        LinkedHashSet<String> ordered = new LinkedHashSet<>();
        LinkedHashSet<String> all = new LinkedHashSet<>();

        String route = shell("ip route get 1.1.1.1", 6);
        if (isDenied(route)) route = shell("ip route", 6);
        for (String ip : extractIps(route, srcPattern)) {
            if (validIp(ip)) ordered.add(ip);
        }
        String[] cmds = {
                "getprop dhcp.wlan0.ipaddress",
                "getprop dhcp.eth0.ipaddress",
                "ip -f inet addr show wlan0",
                "ip -f inet addr show",
                "ifconfig",
                "ip route"
        };
        for (String cmd : cmds) {
            for (String ip : extractIps(shell(cmd, 6), ipPattern)) {
                if (!validIp(ip)) continue;
                if (cmd.contains("wlan0") || cmd.contains("dhcp")) ordered.add(ip);
                else all.add(ip);
            }
        }
        ordered.addAll(all);
        return new ArrayList<>(ordered);
    }

    private static List<String> extractIps(String text, Pattern p) {
        List<String> out = new ArrayList<>();
        if (text == null) return out;
        Matcher m = p.matcher(text);
        while (m.find()) {
            String candidate = m.group(1);
            if (!out.contains(candidate)) out.add(candidate);
        }
        return out;
    }

    private static boolean validIp(String ip) {
        String[] parts = ip.split("\\.");
        if (parts.length != 4) return false;
        for (String p : parts) {
            int v;
            try { v = Integer.parseInt(p); } catch (NumberFormatException e) { return false; }
            if (v < 0 || v > 255) return false;
        }
        return !(ip.startsWith("127.") || ip.startsWith("0.") || ip.startsWith("169.254.")
                || ip.endsWith(".0") || ip.endsWith(".255"));
    }

    /** 执行会切断自身连接的命令（如 stop adbd）：不等流关闭，最多等几秒取已有输出。 */
    private String execShellDetached(String command) {
        try {
            StreamState ss = openStream("shell:" + command);
            try {
                syncWrite(ss, shellPassword.getBytes("UTF-8"));
                ss.closeLatch.await(3, TimeUnit.SECONDS);
                return cleanShellOutput(ss.output.toString("UTF-8"));
            } finally {
                streams.remove(ss.localId);
            }
        } catch (Exception e) {
            return "执行异常: " + e.getMessage();
        }
    }

    /** 探测局域网内的 ADB 设备：连上后读车机返回的 banner，取出车型/型号。 */
    public String probeTcpDevice(String ip, int port, int timeoutMs) {
        Socket socket = null;
        try {
            socket = new Socket();
            socket.connect(new InetSocketAddress(ip, port), timeoutMs);
            socket.setSoTimeout(timeoutMs);
            InputStream in = socket.getInputStream();
            OutputStream out = socket.getOutputStream();
            byte[] banner = "host::features=shell_v2,cmd\0".getBytes("UTF-8");
            out.write(buildHeader(A_CNXN, A_VERSION, MAX_PAYLOAD, banner.length, checksumOf(banner)));
            out.write(banner);
            out.flush();

            byte[] hdr = readFully(in, 24, timeoutMs);
            int cmd = getInt(hdr, 0), dLen = getInt(hdr, 12);
            if (cmd != A_CNXN) return "";
            byte[] data = dLen > 0 ? readFully(in, dLen, timeoutMs) : new byte[0];
            return parseDeviceBanner(new String(data, "UTF-8"));
        } catch (Exception e) {
            return "";
        } finally {
            try { if (socket != null) socket.close(); } catch (Exception ignored) {}
        }
    }

    /** 从车机 banner 里取型号：ro.product.model > ro.product.name > ro.product.device */
    private static String parseDeviceBanner(String banner) {
        if (banner == null) return "";
        String[] keys = {"ro.product.model", "ro.product.name", "ro.product.device"};
        for (String key : keys) {
            int i = banner.indexOf(key + "=");
            if (i < 0) continue;
            int start = i + key.length() + 1;
            int end = banner.indexOf(';', start);
            if (end < 0) end = banner.length();
            String value = banner.substring(start, end).trim();
            if (!value.isEmpty()) return value;
        }
        return "";
    }

    private static byte[] readFully(InputStream in, int len, int timeoutMs) throws Exception {
        byte[] buf = new byte[len];
        int total = 0;
        long deadline = System.currentTimeMillis() + timeoutMs;
        while (total < len) {
            long remain = deadline - System.currentTimeMillis();
            if (remain <= 0) throw new java.net.SocketTimeoutException("读取超时");
            int r = in.read(buf, total, len - total);
            if (r < 0) throw new java.io.IOException("连接已断开");
            total += r;
        }
        return buf;
    }

    /** 每条重启路径后恢复 USB 会话，供下一条路径继续执行 */
    private void waitUsbReconnect(int seconds, StringBuilder trace) {
        for (int i = 0; i < seconds; i++) {
            sleepQuiet(1000);
            if (connected && !isDenied(shell("id", 3))) {
                trace.append("USB ADB 会话已恢复\n");
                return;
            }
            connect();
        }
        trace.append("USB ADB 会话未能在 ").append(seconds).append(" 秒内恢复\n");
    }

    // ==================== ADB 协议 ====================

    private void performHandshake() throws Exception {
        String bannerStr = "host::features=shell_v2,cmd,stat_v2,ls_v2,fixed_push_mkdir,apex,abb,abb_exec\0";
        byte[] banner = bannerStr.getBytes("UTF-8");
        sendMessage(A_CNXN, A_VERSION, MAX_PAYLOAD, banner);
        lastActivityTime = System.currentTimeMillis();

        // 等待响应，使用较长超时（车机可能响应慢）
        byte[] hdr = readMessageHeaderBlocking(10000);
        if (hdr == null) throw new Exception("读取响应头超时，请检查设备是否已授权USB调试");
        int cmd = getInt(hdr, 0), arg0 = getInt(hdr, 4), arg1 = getInt(hdr, 8), dLen = getInt(hdr, 12);
        logDebug("握手响应: cmd=0x" + Integer.toHexString(cmd) + " arg0=" + arg0 + " arg1=" + arg1 + " dLen=" + dLen);
        byte[] data = dLen > 0 ? readData(dLen) : new byte[0];

        if (cmd == A_AUTH && arg0 == AUTH_TOKEN) {
            log("需要RSA认证...");
            handleAuth(data);
        } else if (cmd == A_CNXN) {
            maxData = Math.max(arg1, 1024);
            log("设备已连接（无需认证），maxData=" + maxData);
        } else {
            throw new Exception("未知响应: 0x" + Integer.toHexString(cmd));
        }
    }

    private void handleAuth(byte[] token) throws Exception {
        KeyPair keyPair = loadOrGenerateKeyPair();

        // 第一步：发送签名
        Signature sig = Signature.getInstance("SHA1withRSA");
        sig.initSign(keyPair.getPrivate());
        sig.update(token);
        sendMessage(A_AUTH, AUTH_SIGNATURE, 0, sig.sign());
        lastActivityTime = System.currentTimeMillis();

        byte[] hdr = readMessageHeaderBlocking(10000);
        if (hdr == null) throw new Exception("认证响应读取超时");
        int cmd = getInt(hdr, 0), arg0 = getInt(hdr, 4), arg1 = getInt(hdr, 8), dLen = getInt(hdr, 12);
        if (dLen > 0) readData(dLen);
        logDebug("认证响应: cmd=0x" + Integer.toHexString(cmd) + " arg0=" + arg0);

        if (cmd == A_CNXN) {
            maxData = Math.max(arg1, 1024);
            log("签名认证成功，maxData=" + maxData);
            return;
        }

        // 第二步：签名被拒绝，发送公钥
        if (cmd == A_AUTH && arg0 == AUTH_TOKEN) {
            log("首次连接，请在车机屏幕上点击\"允许USB调试\"...");
            byte[] pubkey = encodeAdbPublicKey((RSAPublicKey) keyPair.getPublic());
            sendMessage(A_AUTH, AUTH_RSAPUBLICKEY, 0, pubkey);
            lastActivityTime = System.currentTimeMillis();

            // 等待用户确认，最长60秒
            hdr = readMessageHeaderBlocking(60000);
            if (hdr == null) throw new Exception("等待确认超时，请在车机上点击\"允许USB调试\"");
            cmd = getInt(hdr, 0); arg0 = getInt(hdr, 4); arg1 = getInt(hdr, 8); dLen = getInt(hdr, 12);
            if (dLen > 0) readData(dLen);
            if (cmd == A_CNXN) {
                maxData = Math.max(arg1, 1024);
                log("公钥认证成功，maxData=" + maxData);
                return;
            }
        }
        throw new Exception("认证失败: cmd=0x" + Integer.toHexString(cmd));
    }

    private StreamState openStream(String dest) throws Exception {
        if (!connected) throw new Exception("未连接");
        int localId = nextLocalId.getAndIncrement();
        StreamState ss = new StreamState(localId);
        streams.put(localId, ss);
        byte[] destBytes = dest.getBytes("UTF-8");
        byte[] destNull = new byte[destBytes.length + 1];
        System.arraycopy(destBytes, 0, destNull, 0, destBytes.length);
        sendMessage(A_OPEN, localId, 0, destNull);
        lastActivityTime = System.currentTimeMillis();
        if (!ss.openLatch.await(10, TimeUnit.SECONDS)) {
            streams.remove(localId);
            throw new Exception("打开流超时");
        }
        if (!connected) throw new Exception("连接已断开");
        return ss;
    }

    private void closeStream(StreamState ss) {
        try {
            sendMessage(A_CLSE, ss.localId, ss.remoteId, new byte[0]);
            lastActivityTime = System.currentTimeMillis();
        } catch (Exception ignored) {}
        ss.closeLatch.countDown();
        streams.remove(ss.localId);
    }

    private void syncWrite(StreamState ss, byte[] data) throws Exception {
        int offset = 0;
        while (offset < data.length) {
            if (!connected) throw new Exception("连接已断开");
            int len = Math.min(maxData, data.length - offset);
            byte[] chunk = new byte[len];
            System.arraycopy(data, offset, chunk, 0, len);

            ss.writeLatch = new CountDownLatch(1);
            sendMessage(A_WRTE, ss.localId, ss.remoteId, chunk);
            lastActivityTime = System.currentTimeMillis();

            if (!ss.writeLatch.await(15, TimeUnit.SECONDS)) {
                throw new Exception("写入确认超时");
            }
            offset += len;
        }
    }

    // ==================== 后台读取 ====================

    private void startReader() {
        readerRunning = true;
        final int generation = readerGeneration.incrementAndGet();
        new Thread(() -> {
            String exitReason = "unknown";
            while (readerRunning && connected && readerGeneration.get() == generation) {
                try {
                    if (useTcp) {
                        if (tcpSocket == null || tcpSocket.isClosed()) {
                            exitReason = "TCP socket closed";
                            break;
                        }
                    } else {
                        if (connection == null || epIn == null) {
                            exitReason = "USB connection null (connection=" + connection + ", epIn=" + epIn + ")";
                            break;
                        }
                    }

                    byte[] hdr = readMessageHeader();
                    if (hdr == null) continue; // 短轮询超时，正常

                    int cmd = getInt(hdr, 0), arg0 = getInt(hdr, 4), arg1 = getInt(hdr, 8), dLen = getInt(hdr, 12);
                    logDebug("Reader 收到: cmd=0x" + Integer.toHexString(cmd) + "(" + cmdName(cmd) + ")"
                            + " arg0=" + arg0 + " arg1=" + arg1 + " dLen=" + dLen);
                    lastActivityTime = System.currentTimeMillis();
                    readerErrorCount = 0; // 成功读取，重置错误计数

                    byte[] data = dLen > 0 ? readData(dLen) : new byte[0];

                    switch (cmd) {
                        case A_CNXN: {
                            // 设备发来的 CNXN（可能是对我们心跳的响应），忽略即可
                            logDebug("收到设备 CNXN（心跳响应），maxPayload=" + arg1);
                            break;
                        }
                        case A_OKAY: {
                            StreamState ss = streams.get(arg1);
                            if (ss != null) {
                                ss.remoteId = arg0;
                                ss.openLatch.countDown();
                                ss.writeLatch.countDown();
                            } else {
                                logDebug("OKAY for unknown localId=" + arg1);
                            }
                            break;
                        }
                        case A_WRTE: {
                            StreamState ws = streams.get(arg1);
                            if (ws != null) {
                                ws.output.write(data);
                                sendMessage(A_OKAY, arg1, arg0, new byte[0]);
                                lastActivityTime = System.currentTimeMillis();
                            } else {
                                // 流不存在，发送 CLSE 告知对端关闭
                                logDebug("收到 WRTE 但流不存在 (localId=" + arg1 + ")，发送 CLSE");
                                sendMessage(A_CLSE, arg1, arg0, new byte[0]);
                                lastActivityTime = System.currentTimeMillis();
                            }
                            break;
                        }
                        case A_CLSE: {
                            StreamState cs = streams.get(arg1);
                            if (cs != null) {
                                // 唤醒所有等待（包括正在等写入确认的线程）
                                cs.openLatch.countDown();
                                cs.writeLatch.countDown();
                                cs.closeLatch.countDown();
                                // 回复 CLSE 确认（协议要求）
                                try {
                                    sendMessage(A_CLSE, arg1, arg0, new byte[0]);
                                    lastActivityTime = System.currentTimeMillis();
                                } catch (Exception ignored) {}
                            } else {
                                logDebug("CLSE for unknown localId=" + arg1);
                            }
                            break;
                        }
                        case A_AUTH: {
                            // 设备重新请求认证（可能是 adbd 重启了）
                            log("收到设备重新认证请求（adbd可能重启）");
                            break;
                        }
                        default:
                            logDebug("Reader 未处理的消息: cmd=0x" + Integer.toHexString(cmd));
                            break;
                    }
                } catch (java.net.SocketTimeoutException e) {
                    // 轮询超时：只是这段时间没有新数据，不算错误
                } catch (Exception e) {
                    if (readerRunning && connected && readerGeneration.get() == generation) {
                        readerErrorCount++;
                        String msg = e.getMessage();
                        Log.e(TAG, "Reader error #" + readerErrorCount + ": " + msg);
                        writeDiag("E", "Reader error #" + readerErrorCount + ": " + msg
                                + " (connected=" + connected + ", conn=" + connection + ", epIn=" + epIn + ")");
                        if (readerErrorCount > 5) {
                            log("Reader 连续出错 " + readerErrorCount + " 次，尝试重连...");
                            exitReason = "Too many reader errors: " + msg;
                            tryAutoReconnect();
                            break;
                        }
                        // 短暂等待避免快速重试
                        try { Thread.sleep(500); } catch (InterruptedException ignored) {}
                    }
                }
            }
            // Reader 退出时，唤醒所有等待中的 stream
            writeDiag("W", "Reader 线程退出: reason=" + exitReason
                    + ", connected=" + connected + ", readerRunning=" + readerRunning);
            logDebug("Reader 线程退出 (" + exitReason + ")");
            for (StreamState ss : streams.values()) {
                ss.openLatch.countDown();
                ss.writeLatch.countDown();
                ss.closeLatch.countDown();
            }
            // 如果不是主动断开，说明连接意外丢失；
            // 已被新连接取代的旧读线程不参与，否则会误杀新连接
            boolean stale = readerGeneration.get() != generation;
            if (connected && readerRunning && !stale && !exitReason.equals("unknown")) {
                log("连接丢失 (" + exitReason + ")，日志已保存到: "
                        + (diagFile != null ? diagFile.getAbsolutePath() : "未知"));
                if (connectionListener != null) {
                    try { connectionListener.onConnectionLost(exitReason); } catch (Exception ignored) {}
                }
                disconnect("reader_exit:" + exitReason);
            }
        }, "AdbReader").start();
    }

    // ==================== USB 枚举与兼容 ====================

    /**
     * 一次 USB 枚举的结果。
     *
     * 「双公头 + OTG」接法下，手机看到的可能是复合设备（MTP + 调试口），
     * 也可能什么都没枚举到。把每一项都记下来，界面和「USB 检测」都能看到。
     */
    public static final class UsbInfo {
        public UsbDevice device;
        public String desc = "";
        public int vendorId;
        public int productId;
        /** 0 表示没有可用 ADB 接口 */
        public int score;
        public String ifaceSummary = "";
        public String note = "";

        public boolean hasAdb() { return score > 0; }
    }

    /** 扫描当前枚举到的全部 USB 设备（含不是 ADB 的设备） */
    public List<UsbInfo> scanUsbDevices() {
        List<UsbInfo> list = new ArrayList<>();
        if (usbManager == null) return list;
        java.util.Map<String, UsbDevice> devices;
        try {
            devices = usbManager.getDeviceList();
        } catch (Throwable t) {
            writeDiag("E", "检测 USB 设备失败: " + t);
            return list;
        }
        if (devices == null) return list;
        for (UsbDevice device : devices.values()) {
            // 单台设备读描述符失败不能拖垮整个列表：部分 ROM 对未授权设备
            // 调用 getSerialNumber()/getConfiguration() 会抛 SecurityException
            try {
                UsbInfo info = new UsbInfo();
                info.device = device;
                info.vendorId = device.getVendorId();
                info.productId = device.getProductId();
                info.desc = formatDeviceDesc(device);
                info.ifaceSummary = describeInterfaces(device);
                List<IfacePick> picks = rankAdbInterfaces(device);
                info.score = picks.isEmpty() ? 0 : picks.get(0).score;
                if (!info.hasAdb()) info.note = "无 ADB 接口";
                list.add(info);
            } catch (Throwable t) {
                writeDiag("W", "读取 USB 设备信息失败: " + t);
            }
        }
        Collections.sort(list, (a, b) -> {
            if (a.hasAdb() != b.hasAdb()) return a.hasAdb() ? -1 : 1;
            return b.score - a.score;
        });
        return list;
    }

    /** USB 诊断文本：日志与「USB 检测」页共用 */
    public String usbDiagnostics() {
        StringBuilder sb = new StringBuilder();
        List<UsbInfo> list = scanUsbDevices();

        sb.append("检测到 ").append(list.size()).append(" 个 USB 设备").append('\n');
        int idx = 1;
        for (UsbInfo info : list) {
            sb.append(idx++).append(") ").append(info.desc).append('\n');
            sb.append("    ").append(String.format(Locale.US, "VID:PID %04X:%04X", info.vendorId, info.productId))
              .append(" · 接口 ").append(info.ifaceSummary).append('\n');
            sb.append("    ").append(info.hasAdb() ? "ADB 可用（匹配度 " + info.score + "）" : info.note)
              .append('\n');
        }

        sb.append('\n');
        sb.append("机型：").append(Build.MANUFACTURER).append(' ').append(Build.MODEL)
          .append(" · Android ").append(Build.VERSION.RELEASE).append('\n');
        boolean host = context.getPackageManager().hasSystemFeature(PackageManager.FEATURE_USB_HOST);
        sb.append("USB 主机模式：").append(host ? "支持" : "不支持").append('\n');
        sb.append("系统 USB 状态：").append(lastUsbState.isEmpty() ? "（未收到广播）" : lastUsbState)
          .append('\n');

        if (!lastUsbError.isEmpty()) sb.append("最近一次失败：").append(lastUsbError).append('\n');
        return sb.toString().trim();
    }



    /** 一个候选接口；config 非空表示它不在当前 configuration 里，需要先切换 */
    private static final class IfacePick {
        final UsbInterface iface;
        final UsbConfiguration config;
        final int score;

        IfacePick(UsbInterface iface, UsbConfiguration config, int score) {
            this.iface = iface;
            this.config = config;
            this.score = score;
        }
    }

    /**
     * 盲试用的接口候选：把所有带批量端点的接口都列出来，靠握手验证哪个是 ADB 口。
     *
     * 排序规则：有批量 IN+OUT 的排前面（ADB 口一定有两个方向），
     * 其次按端点数多者优先（越像调试口越可能是）。
     */
    private List<IfacePick> candidateInterfaces(UsbDevice device) {
        List<IfacePick> out = new ArrayList<>();
        try {
            for (int i = 0; i < device.getInterfaceCount(); i++) {
                UsbInterface iface = device.getInterface(i);
                if (!hasBulkInOut(iface)) continue;
                int bonus = 0;
                if (iface.getInterfaceClass() == 0xFF) bonus = 30;
                else if (iface.getInterfaceClass() == 0x02 || iface.getInterfaceClass() == 0x0A) bonus = 20;
                out.add(new IfacePick(iface, null, 40 + bonus + iface.getEndpointCount()));
            }
        } catch (Throwable t) {
            writeDiag("W", "盲试接口枚举失败: " + t);
        }
        // 其它 configuration 里的接口也一并试
        try {
            int cfgCount = device.getConfigurationCount();
            for (int ci = 1; ci < cfgCount; ci++) {
                UsbConfiguration cfg = device.getConfiguration(ci);
                if (cfg == null) continue;
                for (int i = 0; i < cfg.getInterfaceCount(); i++) {
                    UsbInterface iface = cfg.getInterface(i);
                    if (!hasBulkInOut(iface)) continue;
                    out.add(new IfacePick(iface, cfg, 40 + iface.getEndpointCount()));
                }
            }
        } catch (Throwable t) {
            writeDiag("W", "盲试 configuration 枚举失败: " + t);
        }
        Collections.sort(out, (a, b) -> b.score - a.score);
        if (!out.isEmpty()) {
            writeDiag("I", "接口启发式没匹配上，改用盲试，共 " + out.size() + " 个候选接口");
        }
        return out;
    }

    /** 列出设备上所有可能是 ADB 的接口，按可信度从高到低 */
    private List<IfacePick> rankAdbInterfaces(UsbDevice device) {
        List<IfacePick> out = new ArrayList<>();
        // configuration 0 就是当前激活的配置，device.getInterface() 取的就是它，
        // 所以它天然被下面第一个循环覆盖；但仍要显式再走一遍，
        // 因为「切换配置」需要拿到 UsbConfiguration 对象才能 setConfiguration。
        try {
            for (int i = 0; i < device.getInterfaceCount(); i++) {
                UsbInterface iface = device.getInterface(i);
                int s = ifaceScore(iface);
                if (s > 0) out.add(new IfacePick(iface, null, s));
            }
        } catch (Throwable t) {
            writeDiag("W", "读取接口失败: " + t);
        }
        // 少数车机的调试口在第二个 configuration 里
        try {
            int cfgCount = device.getConfigurationCount();
            for (int ci = 0; ci < cfgCount; ci++) {
                UsbConfiguration cfg = device.getConfiguration(ci);
                if (cfg == null) continue;
                // 当前配置已经在上面按「不切换」处理过，跳过避免重复握手
                if (ci == 0 && cfg.getInterfaceCount() == device.getInterfaceCount()) continue;
                for (int i = 0; i < cfg.getInterfaceCount(); i++) {
                    UsbInterface iface = cfg.getInterface(i);
                    int s = ifaceScore(iface);
                    if (s > 0) out.add(new IfacePick(iface, cfg, s));
                }
            }
        } catch (Throwable t) {
            writeDiag("W", "读取 configuration 失败: " + t);
        }
        // 同一台设备可能把同一个接口以不同配置各报一次，去重后按分数排序
        Collections.sort(out, (a, b) -> b.score - a.score);
        List<IfacePick> dedup = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        for (IfacePick p : out) {
            String key = p.iface.getId() + "@" + (p.config == null ? "cur" : p.config.getId());
            if (seen.add(key)) dedup.add(p);
        }
        // 分数完全相同但配置不同的情况，保留两种配置都试一遍
        if (dedup.size() < out.size()) {
            for (IfacePick p : out) {
                boolean dup = false;
                for (IfacePick q : dedup) {
                    if (q.iface.getId() == p.iface.getId()) { dup = true; break; }
                }
                if (!dup) dedup.add(p);
            }
        }
        return dedup;
    }

    /**
     * 接口像不像 ADB：
     *   100 = 标准调试口 0xFF/0x42/0x01
     *    85 = 调试口变体（protocol 不是 1）
     *    78 = 厂商自定义调试口（class 0xFF 但 subclass 不是 0x42）
     *    75 = CDC 类接口（0x02/0x0A），部分车机把调试口报成 CDC
     *    70 = 其余 class 0xFF 接口
     *    50 = 未声明 class 且有两个批量端点的接口（最后兜底，靠握手验证）
     *
     * 分数只是「先试谁」的顺序，真正能否连上仍以握手结果为准。
     */
    private static int ifaceScore(UsbInterface iface) {
        int c = iface.getInterfaceClass();
        int s = iface.getInterfaceSubclass();
        int p = iface.getInterfaceProtocol();
        if (c == 0xFF && s == 0x42 && p == 0x01) return 100;
        if (c == 0xFF && s == 0x42) return 85;
        // 厂商自定义调试口：class=255 且 subclass 是常见的调试标识
        if (c == 0xFF && (s == 0x01 || s == 0x03 || s == 0xFF)) return 78;
        // CDC 类（虚拟串口）：有些车机把 ADB 口报成 CDC
        if (c == 0x02 || c == 0x0A) return 75;
        if (c == 0xFF) return 70;
        // 兜底只认「未声明 class」的接口：存储/打印/音视频类接口虽然也有两个批量端点，
        // 但不是调试口，盲试只会白白等握手超时。
        if (c == 0x00 && hasBulkInOut(iface)) return iface.getEndpointCount() == 2 ? 50 : 45;
        return 0;
    }

    private static boolean hasBulkInOut(UsbInterface iface) {
        boolean in = false, out = false;
        for (int i = 0; i < iface.getEndpointCount(); i++) {
            UsbEndpoint ep = iface.getEndpoint(i);
            if (ep.getType() != UsbConstants.USB_ENDPOINT_XFER_BULK) continue;
            if (ep.getDirection() == UsbConstants.USB_DIR_IN) in = true; else out = true;
        }
        return in && out;
    }

    /** 接口概览：class/sub/proto + 端点数量，排查用 */
    private static String describeInterfaces(UsbDevice device) {
        StringBuilder sb = new StringBuilder();
        try {
            for (int i = 0; i < device.getInterfaceCount(); i++) {
                UsbInterface it = device.getInterface(i);
                if (sb.length() > 0) sb.append(" | ");
                sb.append(it.getInterfaceClass()).append('/')
                  .append(it.getInterfaceSubclass()).append('/')
                  .append(it.getInterfaceProtocol())
                  .append('(').append(it.getEndpointCount()).append("ep)");
            }
            if (device.getConfigurationCount() > 1) {
                sb.append(" · ").append(device.getConfigurationCount()).append(" 个配置");
            }
        } catch (Throwable ignored) {
        }
        return sb.length() == 0 ? "无接口" : sb.toString();
    }

    // ==================== USB 插拔监听 ====================

    /** USB 插拔回调，在广播线程（主线程）触发 */
    public void setUsbChangeListener(UsbEventListener listener) { this.usbChangeListener = listener; }

    /** 收到插入广播时把设备记下来，供 getDeviceList 尚未同步时兜底 */
    public void noteAttachedDevice(UsbDevice device) {
        if (device != null) this.attachDevice = device;
    }

    /** 把一台设备整理成 UsbInfo（枚举与兜底共用） */
    private UsbInfo describeDevice(UsbDevice device) {
        UsbInfo info = new UsbInfo();
        info.device = device;
        info.vendorId = device.getVendorId();
        info.productId = device.getProductId();
        info.desc = formatDeviceDesc(device);
        info.ifaceSummary = describeInterfaces(device);
        List<IfacePick> picks = rankAdbInterfaces(device);
        info.score = picks.isEmpty() ? 0 : picks.get(0).score;
        if (!info.hasAdb()) info.note = "无 ADB 接口";
        return info;
    }

    /**
     * 主动向系统要 USB 权限。
     *
     * 有些机型插上后不会自动弹授权窗（或弹窗被系统拦掉），用户无从下手。
     * 这里把当前枚举到的设备（以及插入广播记下的设备）逐个请求一次，
     * 让系统把授权对话框弹出来。返回 null 表示成功（至少弹出了请求），
     * 返回字符串表示失败原因。
     */
    public String requestUsbPermission() {
        if (usbManager == null) return "USB 管理器不可用";
        java.util.Map<String, UsbDevice> list = usbManager.getDeviceList();
        List<UsbDevice> targets = new ArrayList<>();
        if (list != null) targets.addAll(list.values());
        if (attachDevice != null && !targets.contains(attachDevice)) targets.add(attachDevice);
        if (targets.isEmpty()) return "没有检测到 USB 设备，请先插好数据线";

        String lastReason = "系统未弹出授权窗口";
        for (UsbDevice dev : targets) {
            try {
                if (usbManager.hasPermission(dev)) {
                    return "这台设备已经有 USB 权限了，可直接连接";
                }
            } catch (Throwable ignored) {
            }
            if (requestPermission(usbManager, dev)) return null;
        }
        return lastReason;
    }

    public void startUsbWatch() {
        if (usbEventReceiver != null) return;
        usbEventReceiver = new BroadcastReceiver() {
            @Override public void onReceive(Context ctx, Intent intent) {
                String action = intent.getAction();
                if (UsbManager.ACTION_USB_DEVICE_ATTACHED.equals(action)) {
                    try {
                        UsbDevice dev = intent.getParcelableExtra(UsbManager.EXTRA_DEVICE);
                        if (dev != null) noteAttachedDevice(dev);
                    } catch (Exception ignored) {
                    }
                }
                if (ACTION_USB_STATE.equals(action)) captureUsbState(intent);
                writeDiag("I", "USB 事件: " + action + (lastUsbState.isEmpty() ? "" : " [" + lastUsbState + "]"));
                UsbEventListener target = usbChangeListener;
                if (target != null) {
                    try { target.onUsbEvent(action); } catch (Exception ignored) {}
                }
            }
        };
        IntentFilter filter = new IntentFilter();
        filter.addAction(UsbManager.ACTION_USB_DEVICE_ATTACHED);
        filter.addAction(UsbManager.ACTION_USB_DEVICE_DETACHED);
        filter.addAction(ACTION_USB_STATE);
        // 这三个都是系统广播：Android 13+ 用 NOT_EXPORTED 收不到，插拔就不会自动刷新
        if (!registerReceiverCompat(usbEventReceiver, filter)) {
            writeDiag("E", "注册 USB 监听失败");
        }
    }

    public void stopUsbWatch() {
        if (usbEventReceiver != null) {
            try { context.unregisterReceiver(usbEventReceiver); } catch (Exception ignored) {}
            usbEventReceiver = null;
        }
    }

    /** 记录 android.hardware.usb.action.USB_STATE 的 extras：能看出 connected/configured/adb */
    private void captureUsbState(Intent intent) {
        Bundle extras = intent.getExtras();
        if (extras == null) { lastUsbState = ""; return; }
        StringBuilder sb = new StringBuilder();
        for (String key : extras.keySet()) {
            if (sb.length() > 0) sb.append(' ');
            sb.append(key).append('=').append(extras.get(key));
        }
        lastUsbState = sb.toString();
    }

    // ==================== USB 权限 ====================

    private boolean requestPermission(UsbManager mgr, UsbDevice device) {
        final CountDownLatch latch = new CountDownLatch(1);
        final boolean[] granted = {false};
        BroadcastReceiver receiver = new BroadcastReceiver() {
            @Override public void onReceive(Context ctx, Intent intent) {
                if (USB_PERMISSION_ACTION.equals(intent.getAction())) {
                    granted[0] = intent.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false);
                    latch.countDown();
                }
            }
        };
        IntentFilter filter = new IntentFilter(USB_PERMISSION_ACTION);
        // 授权结果由系统（UsbManager）发回：Android 14 起 RECEIVER_NOT_EXPORTED
        // 会把系统广播一起过滤掉，导致弹窗点了「允许」也收不到回执 → 空等到超时。
        // 这里必须用 EXPORTED，并靠 action 名 + setPackage 限定来源。
        if (!registerReceiverCompat(receiver, filter)) {
            writeDiag("E", "注册 USB 授权接收器失败");
            return false;
        }

        // Android 14 起，FLAG_MUTABLE 的 PendingIntent 必须是显式 Intent，
        // 否则创建时直接抛 IllegalArgumentException（旧版这里会静默失败/崩溃）。
        Intent permIntent = new Intent(USB_PERMISSION_ACTION).setPackage(context.getPackageName());
        android.app.PendingIntent pi;
        try {
            pi = android.app.PendingIntent.getBroadcast(
                    context, device.getDeviceId(), permIntent,
                    android.app.PendingIntent.FLAG_MUTABLE
                            | android.app.PendingIntent.FLAG_UPDATE_CURRENT);
        } catch (Throwable t) {
            // 个别 ROM 对 FLAG_MUTABLE 不兼容，退回旧 flag
            try {
                pi = android.app.PendingIntent.getBroadcast(
                        context, device.getDeviceId(), permIntent,
                        android.app.PendingIntent.FLAG_UPDATE_CURRENT);
            } catch (Throwable t2) {
                writeDiag("E", "创建授权 PendingIntent 失败: " + t2);
                unregisterQuiet(receiver);
                return false;
            }
        }
        try {
            mgr.requestPermission(device, pi);
        } catch (Throwable e) {
            writeDiag("E", "requestPermission 异常: " + e.getMessage());
            unregisterQuiet(receiver);
            return false;
        }

        boolean answered;
        try {
            answered = latch.await(PERMISSION_TIMEOUT_MS, TimeUnit.MILLISECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            answered = false;
        }
        unregisterQuiet(receiver);
        if (!answered) {
            writeDiag("W", "USB 授权 " + (PERMISSION_TIMEOUT_MS / 1000) + " 秒内没有回执（弹窗可能被系统/安全中心拦下）");
            return false;
        }
        if (!granted[0]) writeDiag("W", "用户在授权弹窗选择了拒绝");
        return granted[0];
    }

    /** 注册动态接收器：系统广播在 Android 13+ 也必须走 EXPORTED，否则收不到 */
    private boolean registerReceiverCompat(BroadcastReceiver receiver, IntentFilter filter) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                context.registerReceiver(receiver, filter, Context.RECEIVER_EXPORTED);
            } else {
                context.registerReceiver(receiver, filter);
            }
            return true;
        } catch (Throwable t) {
            writeDiag("E", "registerReceiver 失败: " + t);
            return false;
        }
    }

    private void unregisterQuiet(BroadcastReceiver receiver) {
        try { context.unregisterReceiver(receiver); } catch (Throwable ignored) {}
    }

    private static void sleep(long ms) {
        try { Thread.sleep(ms); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
    }

    // ==================== 传输层读写 ====================

    /** 非阻塞轮询读取消息头（短超时，返回null表示无数据） */
    private byte[] readMessageHeader() throws Exception {
        if (useTcp) {
            // TCP 是阻塞流：用短超时做轮询，超时抛出去让读线程当成"暂无数据"
            return tcpReadExact(24, TCP_POLL_TIMEOUT);
        }
        try {
            if (connection == null || epIn == null) return null;
            byte[] buf = new byte[24];
            int r = connection.bulkTransfer(epIn, buf, 24, USB_HEADER_TIMEOUT);
            if (r == 24) {
                logDebug("RX HEAD: " + hexDump(buf) + " cmd=0x" + Integer.toHexString(getInt(buf, 0))
                        + " arg0=" + getInt(buf, 4) + " arg1=" + getInt(buf, 8) + " dLen=" + getInt(buf, 12));
                return buf;
            }
            if (r < 0) return null; // 超时
            if (r == 0) return null; // 无数据
            // 部分读取，重试补全
            Log.w(TAG, "Partial header: " + r + "/24 bytes, retrying...");
            writeDiag("W", "Partial header: " + r + "/24 bytes");
            int remaining = 24 - r;
            int r2 = connection.bulkTransfer(epIn, buf, r, remaining, USB_DATA_TIMEOUT);
            if (r2 == remaining) {
                logDebug("RX HEAD (retry): " + hexDump(buf));
                return buf;
            }
            Log.w(TAG, "Incomplete header after retry: " + (r + Math.max(r2, 0)));
            writeDiag("W", "Incomplete header after retry: " + (r + Math.max(r2, 0)));
            return null;
        } catch (Exception e) {
            writeDiag("E", "readHeader 异常: " + e.getMessage());
            return null;
        }
    }

    /** 阻塞读取消息头（长超时，用于握手阶段） */
    private byte[] readMessageHeaderBlocking(int timeoutMs) {
        try {
            if (useTcp) {
                return tcpReadExact(24, timeoutMs);
            } else {
                if (connection == null || epIn == null) return null;
                byte[] buf = new byte[24];
                long deadline = System.currentTimeMillis() + timeoutMs;
                int total = 0;
                while (total < 24 && System.currentTimeMillis() < deadline) {
                    int remaining = 24 - total;
                    int waitTime = (int) Math.min(deadline - System.currentTimeMillis(), USB_DATA_TIMEOUT);
                    if (waitTime <= 0) break;
                    int r = connection.bulkTransfer(epIn, buf, total, remaining, waitTime);
                    if (r > 0) total += r;
                    else if (r < 0) {
                        // 超时，继续重试
                    }
                }
                return total == 24 ? buf : null;
            }
        } catch (Exception e) {
            return null;
        }
    }

    private byte[] readData(int len) throws Exception {
        if (useTcp) {
            return tcpReadExact(len, TCP_TIMEOUT);
        } else {
            if (connection == null || epIn == null) throw new Exception("USB未连接");
            byte[] buf = new byte[len];
            int total = 0;
            long deadline = System.currentTimeMillis() + USB_DATA_TIMEOUT;
            while (total < len && System.currentTimeMillis() < deadline) {
                int remaining = len - total;
                int chunkSize = Math.min(remaining, MAX_PAYLOAD);
                int waitTime = (int) Math.min(deadline - System.currentTimeMillis(), USB_DATA_TIMEOUT);
                if (waitTime <= 0) break;
                int r = connection.bulkTransfer(epIn, buf, total, chunkSize, waitTime);
                if (r > 0) total += r;
                else if (r < 0) {
                    // 超时但未读完，继续重试
                    Log.w(TAG, "readData partial: " + total + "/" + len);
                }
            }
            if (total < len) throw new Exception("USB读取不完整: " + total + "/" + len);
            return buf;
        }
    }

    private void sendMessage(int cmd, int arg0, int arg1, byte[] data) throws Exception {
        int dLen = data != null ? data.length : 0;
        byte[] header = buildHeader(cmd, arg0, arg1, dLen, checksumOf(data));

        String cmdName = cmdName(cmd);
        logDebug("TX " + cmdName + " arg0=" + arg0 + " arg1=" + arg1 + " dLen=" + dLen);

        synchronized (writeLock) {
            if (useTcp) {
                if (tcpOut == null) throw new Exception("WiFi未连接");
                tcpOut.write(header);
                if (dLen > 0) tcpOut.write(data);
                tcpOut.flush();
            } else {
                if (connection == null || epOut == null) throw new Exception("USB未连接");
                int ret = connection.bulkTransfer(epOut, header, 24, USB_WRITE_TIMEOUT);
                if (ret < 0) {
                    writeDiag("E", "TX head failed ret=" + ret);
                    throw new Exception("发送消息头失败 (ret=" + ret + ")");
                }
                if (dLen > 0) {
                    int offset = 0;
                    while (offset < dLen) {
                        int chunkSize = Math.min(dLen - offset, MAX_PAYLOAD);
                        ret = connection.bulkTransfer(epOut, data, offset, chunkSize, USB_WRITE_TIMEOUT);
                        if (ret < 0) {
                            writeDiag("E", "TX data failed at offset=" + offset + " ret=" + ret);
                            throw new Exception("发送数据失败 (ret=" + ret + ")");
                        }
                        offset += ret;
                    }
                }
            }
        }
    }

    /** 组装 24 字节 ADB 消息头 */
    private static byte[] buildHeader(int cmd, int arg0, int arg1, int dLen, int check) {
        int magic = cmd ^ 0xFFFFFFFF;
        ByteBuffer header = ByteBuffer.allocate(24).order(ByteOrder.LITTLE_ENDIAN);
        header.putInt(cmd); header.putInt(arg0); header.putInt(arg1);
        header.putInt(dLen); header.putInt(check); header.putInt(magic);
        return header.array();
    }

    /** 使用 long 计算 checksum 避免溢出，然后取低 32 位 */
    private static int checksumOf(byte[] data) {
        long sum = 0;
        if (data != null) for (byte b : data) sum += (b & 0xFF);
        return (int) (sum & 0xFFFFFFFFL);
    }

    private static String cmdName(int cmd) {
        switch (cmd) {
            case A_CNXN: return "CNXN";
            case A_AUTH: return "AUTH";
            case A_OPEN: return "OPEN";
            case A_OKAY: return "OKAY";
            case A_CLSE: return "CLSE";
            case A_WRTE: return "WRTE";
            default: return "CMD_0x" + Integer.toHexString(cmd);
        }
    }

    private static String hexDump(byte[] buf) {
        StringBuilder sb = new StringBuilder();
        int n = Math.min(buf.length, 32);
        for (int i = 0; i < n; i++) {
            sb.append(String.format("%02X ", buf[i] & 0xFF));
        }
        if (buf.length > 32) sb.append("...(+" + (buf.length - 32) + "B)");
        return sb.toString().trim();
    }

    private byte[] tcpReadExact(int len) throws Exception {
        return tcpReadExact(len, TCP_TIMEOUT);
    }

    /**
     * 从 TCP 缓冲里取满 len 字节。
     *
     * 超时抛 SocketTimeoutException；已经收到的半截留在缓冲里，下次接着读，
     * 不会因为一次超时把消息流读错位。
     */
    private byte[] tcpReadExact(int len, int timeoutMs) throws Exception {
        if (tcpIn == null) throw new java.io.IOException("WiFi未连接");
        long deadline = System.currentTimeMillis() + timeoutMs;
        while (tcpBufLen - tcpBufPos < len) {
            long remain = deadline - System.currentTimeMillis();
            if (remain <= 0) throw new java.net.SocketTimeoutException("TCP读取超时");
            setTcpTimeout((int) Math.max(1, Math.min(remain, TCP_POLL_TIMEOUT)));
            tcpFill();
        }
        byte[] out = new byte[len];
        System.arraycopy(tcpBuf, tcpBufPos, out, 0, len);
        tcpBufPos += len;
        if (tcpBufPos == tcpBufLen) { tcpBufPos = 0; tcpBufLen = 0; }
        return out;
    }

    private void tcpFill() throws Exception {
        if (tcpBufPos > 0 && tcpBufPos == tcpBufLen) { tcpBufPos = 0; tcpBufLen = 0; }
        if (tcpBufLen == tcpBuf.length) {
            System.arraycopy(tcpBuf, tcpBufPos, tcpBuf, 0, tcpBufLen - tcpBufPos);
            tcpBufLen -= tcpBufPos;
            tcpBufPos = 0;
        }
        int r = tcpIn.read(tcpBuf, tcpBufLen, tcpBuf.length - tcpBufLen);
        if (r < 0) throw new java.io.IOException("WiFi连接已断开");
        tcpBufLen += r;
    }

    private void setTcpTimeout(int ms) {
        try { if (tcpSocket != null) tcpSocket.setSoTimeout(ms); } catch (Exception ignored) {}
    }

    private static int getInt(byte[] buf, int offset) {
        return ByteBuffer.wrap(buf, offset, 4).order(ByteOrder.LITTLE_ENDIAN).getInt();
    }

    // ==================== RSA 密钥 ====================

    private KeyPair loadOrGenerateKeyPair() throws Exception {
        File privFile = new File(context.getFilesDir(), "adb_private.key");
        File pubFile = new File(context.getFilesDir(), "adb_public.key");
        if (privFile.exists() && pubFile.exists()) {
            KeyFactory kf = KeyFactory.getInstance("RSA");
            return new KeyPair(
                    kf.generatePublic(new X509EncodedKeySpec(readFile(pubFile))),
                    kf.generatePrivate(new PKCS8EncodedKeySpec(readFile(privFile))));
        }
        KeyPairGenerator kpg = KeyPairGenerator.getInstance("RSA");
        kpg.initialize(2048);
        KeyPair kp = kpg.generateKeyPair();
        try (FileOutputStream fos = new FileOutputStream(privFile)) { fos.write(kp.getPrivate().getEncoded()); }
        try (FileOutputStream fos = new FileOutputStream(pubFile)) { fos.write(kp.getPublic().getEncoded()); }
        return kp;
    }

    private byte[] encodeAdbPublicKey(RSAPublicKey pubKey) throws Exception {
        BigInteger mod = pubKey.getModulus(), exp = pubKey.getPublicExponent();
        int modLen = (mod.bitLength() + 7) / 8, wordLen = modLen / 4;
        byte[] modBytes = mod.toByteArray();
        if (modBytes.length > modLen) {
            byte[] t = new byte[modLen];
            System.arraycopy(modBytes, modBytes.length - modLen, t, 0, modLen);
            modBytes = t;
        }
        byte[] leMod = new byte[modLen];
        for (int i = 0; i < modLen; i++) leMod[i] = modBytes[modLen - 1 - i];
        BigInteger r = BigInteger.ONE.shiftLeft(modLen * 8);
        byte[] rrBytes = r.multiply(r).mod(mod).toByteArray();
        if (rrBytes.length > modLen) {
            byte[] t = new byte[modLen];
            System.arraycopy(rrBytes, rrBytes.length - modLen, t, 0, modLen);
            rrBytes = t;
        }
        byte[] leRr = new byte[modLen];
        for (int i = 0; i < modLen; i++) leRr[i] = rrBytes[modLen - 1 - i];
        ByteBuffer buf = ByteBuffer.allocate(4 + 4 + modLen + modLen + 4).order(ByteOrder.LITTLE_ENDIAN);
        buf.putInt(wordLen);
        buf.putInt(mod.modInverse(BigInteger.ONE.shiftLeft(32)).negate().intValue());
        buf.put(leMod); buf.put(leRr); buf.putInt(exp.intValue());
        return (Base64.encodeToString(buf.array(), Base64.NO_WRAP) + " adb@diplay\0").getBytes("UTF-8");
    }

    // ==================== 工具 ====================

    private static byte[] concat(byte[] a, byte[] b) {
        byte[] r = new byte[a.length + b.length];
        System.arraycopy(a, 0, r, 0, a.length);
        System.arraycopy(b, 0, r, a.length, b.length);
        return r;
    }

    private static byte[] readFile(File f) throws Exception {
        byte[] buf = new byte[(int) f.length()];
        try (FileInputStream fis = new FileInputStream(f)) { fis.read(buf); }
        return buf;
    }

    private static class StreamState {
        final int localId;
        volatile int remoteId;
        final ByteArrayOutputStream output = new ByteArrayOutputStream();
        final CountDownLatch openLatch = new CountDownLatch(1);
        volatile CountDownLatch writeLatch = new CountDownLatch(1);
        final CountDownLatch closeLatch = new CountDownLatch(1);
        StreamState(int id) { this.localId = id; }
    }
}
