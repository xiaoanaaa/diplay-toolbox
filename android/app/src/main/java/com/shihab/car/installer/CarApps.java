package com.shihab.car.installer;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 车机应用管理：读取车机已安装应用（包名/版本/安装路径），支持启动与卸载。
 */
final class CarApps {

    static final class Item {
        String pkg = "";
        String version = "";
        String apkPath = "";
        boolean system = false;
    }

    private CarApps() {}

    /**
     * 读取应用列表。
     *
     * @param includeSystem true 包含系统应用，false 仅三方应用
     */
    static List<Item> list(AdbManager adb, boolean includeSystem) {
        List<Item> result = new ArrayList<>();
        String out = adb.shell(includeSystem ? "pm list packages -f" : "pm list packages -3 -f");
        if (out == null || out.contains("未连接") || out.contains("执行异常")) return result;

        Map<String, Item> map = new LinkedHashMap<>();
        for (String raw : out.split("\n")) {
            String line = raw.trim();
            if (!line.startsWith("package:")) continue;
            String body = line.substring("package:".length()).trim();
            String path = "";
            int eq = body.lastIndexOf('=');
            if (eq > 0) {
                path = body.substring(0, eq);
                body = body.substring(eq + 1);
            }
            body = body.trim();
            if (body.isEmpty()) continue;
            Item item = new Item();
            item.pkg = body;
            item.apkPath = path;
            map.put(body, item);
        }
        if (map.isEmpty()) return result;

        Map<String, String[]> details = parseDumpsys(adb.shell("dumpsys package packages"));
        for (Map.Entry<String, Item> e : map.entrySet()) {
            String[] d = details.get(e.getKey());
            if (d == null) continue;
            if (d[0] != null) e.getValue().version = d[0];
            e.getValue().system = "1".equals(d[1]);
        }
        result.addAll(map.values());
        return result;
    }

    /** 启动应用，返回车机原始输出（由调用方如实展示与判定） */
    static String launch(AdbManager adb, String pkg) {
        String out = adb.shell("monkey -p " + pkg + " -c android.intent.category.LAUNCHER 1");
        return out == null ? "" : out.trim();
    }

    /** 卸载应用，返回车机输出 */
    static String uninstall(AdbManager adb, String pkg) {
        String out = adb.shell("pm uninstall " + pkg);
        return out == null ? "" : out.trim();
    }

    /**
     * 解析 dumpsys package packages：取每个包的 versionName 与系统标记。
     *
     * @return 包名 -> {versionName, isSystem}
     */
    private static Map<String, String[]> parseDumpsys(String dump) {
        Map<String, String[]> map = new LinkedHashMap<>();
        if (dump == null || dump.isEmpty()) return map;

        Pattern pkgPattern = Pattern.compile("Package \\[([^\\]]+)\\]");
        Pattern verPattern = Pattern.compile("versionName=(\\S+)");
        Pattern flagPattern = Pattern.compile("(?:pkgFlags|flags)=\\[([^\\]]*)\\]");

        String current = null;
        String version = null;
        boolean system = false;

        for (String line : dump.split("\n")) {
            Matcher pm = pkgPattern.matcher(line);
            if (pm.find()) {
                if (current != null) map.put(current, new String[]{version, system ? "1" : "0"});
                current = pm.group(1);
                version = null;
                system = false;
                continue;
            }
            if (current == null) continue;
            Matcher vm = verPattern.matcher(line);
            if (vm.find()) {
                version = vm.group(1);
                continue;
            }
            Matcher fm = flagPattern.matcher(line);
            if (fm.find() && fm.group(1).contains("SYSTEM")) system = true;
        }
        if (current != null) map.put(current, new String[]{version, system ? "1" : "0"});
        return map;
    }
}
