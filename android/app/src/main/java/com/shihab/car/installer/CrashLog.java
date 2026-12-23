package com.shihab.car.installer;

import android.content.Context;
import android.os.Build;

import java.io.File;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.text.SimpleDateFormat;
import java.util.Arrays;
import java.util.Date;
import java.util.Locale;

/**
 * 全局未捕获异常记录。
 *
 * 车机工具箱跑在各种 ROM 上，闪退原因必须靠堆栈定位；原来没有任何捕获，
 * 用户反馈只能靠猜。这里把异常写到外部私有目录（无需存储权限，可在文件管理器里找到），
 * 关于页可以直接复制/分享。
 */
public final class CrashLog {

    private static final String DIR_NAME = "crash";
    private static final int KEEP = 10;
    private static File dir;
    private static volatile boolean installed = false;

    private CrashLog() {}

    /** Application.onCreate 调用；重复调用安全 */
    public static void install(Context ctx) {
        if (installed) return;
        installed = true;
        dir = resolveDir(ctx);

        final Thread.UncaughtExceptionHandler previous = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((thread, throwable) -> {
            try {
                write(ctx, "uncaught@" + thread.getName(), throwable);
            } catch (Throwable ignored) {
            }
            if (previous != null) previous.uncaughtException(thread, throwable);
        });
    }

    /** 记录非致命异常（UI 回调、线程池任务等），不改变程序流程 */
    public static void record(Context ctx, String where, Throwable t) {
        try {
            write(ctx, where, t);
        } catch (Throwable ignored) {
        }
    }

    public static File dir(Context ctx) {
        if (dir == null) dir = resolveDir(ctx);
        return dir;
    }

    private static File resolveDir(Context ctx) {
        File base = null;
        try {
            base = ctx.getExternalFilesDir(null);
        } catch (Throwable ignored) {
        }
        if (base == null) base = ctx.getFilesDir();
        File d = new File(base, DIR_NAME);
        if (!d.exists()) {
            try {
                //noinspection ResultOfMethodCallIgnored
                d.mkdirs();
            } catch (Throwable ignored) {
            }
        }
        return d;
    }

    private static synchronized void write(Context ctx, String where, Throwable t) {
        File target = dir(ctx);
        if (target == null) return;
        String ts = new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(new Date());
        File f = new File(target, "crash_" + ts + ".txt");
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        pw.println("时间: " + new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(new Date()));
        pw.println("位置: " + where);
        pw.println("版本: " + versionName(ctx));
        pw.println("机型: " + Build.MANUFACTURER + " " + Build.MODEL + " (" + Build.DEVICE + ")");
        pw.println("系统: Android " + Build.VERSION.RELEASE + " (API " + Build.VERSION.SDK_INT + ")");
        pw.println("ROM: " + safe(Build.DISPLAY));
        pw.println("----");
        t.printStackTrace(pw);
        pw.flush();
        try {
            java.io.FileWriter w = new java.io.FileWriter(f, false);
            w.write(sw.toString());
            w.close();
        } catch (Throwable ignored) {
        }
        trim(target);
    }

    private static String safe(String s) {
        return s == null ? "" : s;
    }

    private static String versionName(Context ctx) {
        try {
            android.content.pm.PackageInfo pi = ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0);
            return pi.versionName + " (" + pi.versionCode + ")";
        } catch (Throwable e) {
            return "?";
        }
    }

    /** 只保留最近 KEEP 份 */
    private static void trim(File d) {
        File[] files = d.listFiles((dir1, name) -> name.startsWith("crash_") && name.endsWith(".txt"));
        if (files == null || files.length <= KEEP) return;
        Arrays.sort(files, (a, b) -> Long.compare(b.lastModified(), a.lastModified()));
        for (int i = KEEP; i < files.length; i++) {
            try {
                //noinspection ResultOfMethodCallIgnored
                files[i].delete();
            } catch (Throwable ignored) {
            }
        }
    }

    /** 最近一份崩溃日志内容；没有则返回空串 */
    public static String latest(Context ctx) {
        File d = dir(ctx);
        if (d == null) return "";
        File[] files = d.listFiles((dir1, name) -> name.startsWith("crash_") && name.endsWith(".txt"));
        if (files == null || files.length == 0) return "";
        Arrays.sort(files, (a, b) -> Long.compare(b.lastModified(), a.lastModified()));
        try {
            byte[] buf = new byte[(int) Math.min(files[0].length(), 64 * 1024)];
            java.io.FileInputStream in = new java.io.FileInputStream(files[0]);
            int n = in.read(buf);
            in.close();
            return new String(buf, 0, Math.max(n, 0), "UTF-8");
        } catch (Throwable e) {
            return "";
        }
    }

    public static int count(Context ctx) {
        File d = dir(ctx);
        if (d == null) return 0;
        File[] files = d.listFiles((dir1, name) -> name.startsWith("crash_") && name.endsWith(".txt"));
        return files == null ? 0 : files.length;
    }

    public static void clear(Context ctx) {
        File d = dir(ctx);
        if (d == null) return;
        File[] files = d.listFiles((dir1, name) -> name.startsWith("crash_") && name.endsWith(".txt"));
        if (files == null) return;
        for (File f : files) {
            try {
                //noinspection ResultOfMethodCallIgnored
                f.delete();
            } catch (Throwable ignored) {
            }
        }
    }
}
