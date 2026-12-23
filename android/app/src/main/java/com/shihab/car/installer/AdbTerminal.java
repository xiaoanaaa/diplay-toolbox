package com.shihab.car.installer;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 车机终端。
 *
 * 两种模式：
 *   COMMAND（默认）：每条命令单独走一次 `adb shell <cmd>`，稳定、不受车机 shell 是否支持交互影响；
 *   SHELL：保持一条交互式 shell 流，cd / export 等状态在命令之间保留。
 *
 * 切换模式会关掉旧的 shell 流；SHELL 模式下车机若不接受交互，自动降级为单次命令模式。
 */
final class AdbTerminal {

    enum Mode { COMMAND, SHELL }

    interface Listener {
        /** 终端输出（增量） */
        void onOutput(String text);

        /** 状态提示 */
        void onStatus(String message, boolean error);
    }

    private final AdbManager adb;
    private final Listener listener;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();

    private AdbManager.ShellSession session;
    private volatile Mode mode = Mode.COMMAND;
    private volatile boolean oneshot = false;
    private volatile boolean busy = false;
    private volatile boolean closed = false;

    AdbTerminal(AdbManager adb, Listener listener) {
        this.adb = adb;
        this.listener = listener;
    }

    /** 建立终端（COMMAND 模式不需要会话，只打一条提示） */
    void open() {
        closed = false;
        if (mode == Mode.COMMAND) {
            listener.onStatus("ADB 命令模式：输入命令回车执行（每条命令单独执行）", false);
            return;
        }
        worker.execute(() -> {
            try {
                AdbManager.ShellSession s = adb.openInteractiveShell();
                // 车机若不支持交互，连接会在密码校验后立刻断开
                Thread.sleep(1200);
                if (s.isClosed()) {
                    adb.closeInteractive(s);
                    oneshot = true;
                    listener.onStatus("车机 shell 不支持交互模式，已切换为单次命令模式", true);
                } else {
                    session = s;
                    listener.onStatus("交互式 shell 已就绪，cd 等状态会保留", false);
                }
            } catch (Exception e) {
                oneshot = true;
                listener.onStatus("交互模式不可用（" + e.getMessage() + "），已切换为单次命令模式", true);
            }
        });
    }

    /** 切换模式；会重建会话 */
    void setMode(Mode next) {
        if (next == mode) return;
        AdbManager.ShellSession old = session;
        session = null;
        if (old != null) adb.closeInteractive(old);
        oneshot = false;
        mode = next;
        closed = false;
        if (next == Mode.SHELL) {
            open();
        } else {
            listener.onStatus("已切到 ADB 命令模式：每条命令单独执行", false);
        }
    }

    Mode mode() {
        return mode;
    }

    /** 下发一条命令 */
    void send(String command) {
        if (closed || command == null || command.trim().isEmpty()) return;
        busy = true;
        worker.execute(() -> {
            try {
                if (mode == Mode.COMMAND) {
                    listener.onOutput("$ " + command + "\n");
                    String out = adb.shell(command);
                    listener.onOutput((out == null ? "" : out) + "\n");
                    return;
                }
                AdbManager.ShellSession s = session;
                if (s != null) {
                    adb.sendInteractive(s, command);
                } else {
                    listener.onOutput("$ " + command + "\n");
                    String out = adb.shell(command);
                    listener.onOutput((out == null ? "" : out) + "\n");
                }
            } catch (Exception e) {
                listener.onOutput("执行异常: " + e.getMessage() + "\n");
            } finally {
                busy = false;
            }
        });
    }

    /** 读取自上次调用以来的终端输出 */
    String pump() {
        AdbManager.ShellSession s = session;
        if (s == null) return "";
        return s.readNew();
    }

    boolean isOneshot() {
        return oneshot;
    }

    boolean isBusy() {
        return busy;
    }

    /** 关掉会话（保留线程池，允许再次 open / 切模式） */
    void close() {
        closed = true;
        AdbManager.ShellSession s = session;
        session = null;
        if (s != null) adb.closeInteractive(s);
    }

    /** 彻底释放（Activity 销毁时用） */
    void shutdown() {
        close();
        worker.shutdownNow();
    }
}
