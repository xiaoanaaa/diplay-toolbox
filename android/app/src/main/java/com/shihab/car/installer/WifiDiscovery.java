package com.shihab.car.installer;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.LinkAddress;
import android.net.LinkProperties;
import android.net.Network;
import android.net.wifi.WifiManager;
import android.os.Build;

import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.net.Socket;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Enumeration;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

/**
 * 局域网设备搜索：在手机所在网段里扫同一个端口，找出开着 ADB 的车机。
 *
 * 兼容三种组网方式：
 *   1) 手机和车机连同一个第三方热点（常规）；
 *   2) 手机连车机的热点（手机是客户端，wlan0 有 IP）；
 *   3) 车机连手机的热点（手机是 AP，热点网卡常叫 ap0/softap0/wlan1，
 *      部分 ROM 不暴露接口地址，只能用常见热点网段兜底扫）。
 *
 * 只做 TCP 端口探测，不碰车机数据；拿到候选后再由 {@link AdbManager#probeTcpDevice}
 * 读一次车机 banner 认出型号。
 */
final class WifiDiscovery {

    /** 一个命中的地址 */
    static final class Hit {
        final String ip;
        final int port;
        String model = "";

        Hit(String ip, int port) {
            this.ip = ip;
            this.port = port;
        }
    }

    private static final int SCAN_TIMEOUT_MS = 400;
    private static final int THREADS = 64;

    /** 常见无线调试端口：车机可能用 5555，也可能用 5554/5556 或随机高位端口 */
    static final int[] COMMON_PORTS = {5555, 5554, 5556, 5557, 5037};

    /** 拿不到本机地址时的兜底网段：安卓热点 / iPhone 热点 / Windows 热点 */
    private static final String[] FALLBACK_PREFIXES = {
            "192.168.43", "192.168.42", "172.20.10", "192.168.137",
    };

    private WifiDiscovery() {
    }

    /**
     * 扫本机所在网段；本机地址取不到时，改扫常见热点网段。
     *
     * @param context   用于取本机 IP
     * @param port      要找的端口，通常是 5555
     * @param timeoutMs 单个地址的连接超时
     */
    static List<Hit> scan(Context context, int port, int timeoutMs) {
        return scan(context, new int[]{port}, timeoutMs);
    }

    /**
     * 扫多个端口与多个网段。
     *
     * 手机同时开着 WiFi 和热点时会有两个网卡地址，只扫其中一个网段就会漏掉车机；
     * 这里把所有能取到的局域网网段都扫一遍，并同时试常见端口。
     */
    static List<Hit> scan(Context context, int[] ports, int timeoutMs) {
        List<Hit> hits = Collections.synchronizedList(new ArrayList<Hit>());

        List<String> prefixes = new ArrayList<>();
        for (String ip : localIpv4All(context)) {
            String p = prefix3(ip);
            if (!p.isEmpty() && !prefixes.contains(p)) prefixes.add(p);
        }
        if (prefixes.isEmpty()) {
            Collections.addAll(prefixes, FALLBACK_PREFIXES);
        }
        int[] usePorts = (ports == null || ports.length == 0) ? new int[]{5555} : ports;

        ExecutorService pool = Executors.newFixedThreadPool(THREADS);
        for (String prefix : prefixes) {
            for (int port : usePorts) {
                for (int i = 1; i <= 254; i++) {
                    final String ip = prefix + "." + i;
                    final int p = port;
                    pool.execute(() -> {
                        if (isOpen(ip, p, timeoutMs)) hits.add(new Hit(ip, p));
                    });
                }
            }
        }
        pool.shutdown();
        try {
            pool.awaitTermination(40, TimeUnit.SECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
        List<Hit> result = new ArrayList<>(hits);
        Collections.sort(result, (a, b) -> {
            int c = compareIp(a.ip, b.ip);
            return c != 0 ? c : (a.port - b.port);
        });
        return result;
    }

    /** 取 IPv4 前三段，形如 192.168.43；解析失败返回空串 */
    private static String prefix3(String ipv4) {
        String[] parts = ipv4.split("\\.");
        if (parts.length != 4) return "";
        return parts[0] + "." + parts[1] + "." + parts[2];
    }

    /** 端口是否开放 */
    private static boolean isOpen(String ip, int port, int timeoutMs) {
        Socket socket = new Socket();
        try {
            socket.connect(new java.net.InetSocketAddress(ip, port), timeoutMs);
            return true;
        } catch (Exception e) {
            return false;
        } finally {
            try { socket.close(); } catch (Exception ignored) {
            }
        }
    }

    /**
     * 本机在局域网里的 IPv4 地址；取不到返回空串。
     *
     * 先遍历网卡（含热点接口 ap0/softap0/wlan1 等），再用 ConnectivityManager
     * 的 LinkProperties 兜底，最后退回 WifiManager。
     */
    static String localIpv4(Context context) {
        List<String> all = localIpv4All(context);
        return all.isEmpty() ? "" : all.get(0);
    }

    /**
     * 列出本机所有局域网 IPv4 地址。
     *
     * 手机同时开 WiFi 和热点时会有 wlan0 和 ap0 两个地址，两个网段都可能连着车机，
     * 只取第一个会漏掉另一个网段上的车机，所以这里全部返回。
     */
    static List<String> localIpv4All(Context context) {
        List<String> out = new ArrayList<>();
        // 1) 网卡枚举：wlan0 / ap0 / softap0 / wlan1 / eth0 / swlan0 ……
        try {
            Enumeration<NetworkInterface> nis = NetworkInterface.getNetworkInterfaces();
            while (nis != null && nis.hasMoreElements()) {
                NetworkInterface ni = nis.nextElement();
                try {
                    if (!ni.isUp() || ni.isLoopback()) continue;
                } catch (Throwable ignored) {
                    continue;
                }
                String name = ni.getName() == null ? "" : ni.getName().toLowerCase();
                if (!isLanInterface(name)) continue;
                try {
                    Enumeration<InetAddress> addrs = ni.getInetAddresses();
                    while (addrs.hasMoreElements()) {
                        InetAddress addr = addrs.nextElement();
                        if (addr instanceof Inet4Address && !addr.isLoopbackAddress()
                                && !addr.isLinkLocalAddress()) {
                            String ip = addr.getHostAddress();
                            if (usable(ip) && !out.contains(ip)) out.add(ip);
                        }
                    }
                } catch (Throwable ignored) {
                }
            }
        } catch (Exception ignored) {
        }

        // 2) ConnectivityManager：能拿到热点/共享网络里没暴露成普通网卡的地址
        try {
            ConnectivityManager cm = (ConnectivityManager)
                    context.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm != null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                for (Network network : cm.getAllNetworks()) {
                    LinkProperties lp = cm.getLinkProperties(network);
                    if (lp == null) continue;
                    for (LinkAddress la : lp.getLinkAddresses()) {
                        InetAddress addr = la.getAddress();
                        if (addr instanceof Inet4Address && !addr.isLoopbackAddress()
                                && !addr.isLinkLocalAddress()) {
                            String ip = addr.getHostAddress();
                            if (usable(ip) && !out.contains(ip)) out.add(ip);
                        }
                    }
                }
            }
        } catch (Exception ignored) {
        }

        // 3) WifiManager 兜底
        try {
            WifiManager wm = (WifiManager) context.getApplicationContext()
                    .getSystemService(Context.WIFI_SERVICE);
            if (wm != null && wm.getConnectionInfo() != null) {
                int raw = wm.getConnectionInfo().getIpAddress();
                if (raw != 0) {
                    String ip = String.format("%d.%d.%d.%d", raw & 0xFF, (raw >> 8) & 0xFF,
                            (raw >> 16) & 0xFF, (raw >> 24) & 0xFF);
                    if (usable(ip) && !out.contains(ip)) out.add(ip);
                }
            }
        } catch (Exception ignored) {
        }
        return out;
    }

    /** 只有局域网接口才算：热点接口在不同厂商 ROM 上叫法不同，这里一并收进来 */
    private static boolean isLanInterface(String name) {
        return name.startsWith("wlan") || name.startsWith("eth")
                || name.startsWith("ap") || name.startsWith("softap")
                || name.startsWith("swlan") || name.startsWith("bridge")
                || name.startsWith("p2p");
    }

    /** 排除 0.x / 127.x / 169.254.x 这类不能当扫描基准的地址 */
    private static boolean usable(String ip) {
        return ip != null && !ip.isEmpty()
                && !ip.startsWith("0.") && !ip.startsWith("127.")
                && !ip.startsWith("169.254.");
    }

    private static int compareIp(String a, String b) {
        String[] pa = a.split("\\.");
        String[] pb = b.split("\\.");
        for (int i = 0; i < 4 && i < pa.length && i < pb.length; i++) {
            int diff = Integer.parseInt(pa[i]) - Integer.parseInt(pb[i]);
            if (diff != 0) return diff;
        }
        return 0;
    }
}
