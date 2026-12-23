package com.shihab.car.installer;

import android.app.Application;

/** 进程入口：安装全局崩溃捕获 */
public class DiPlayApp extends Application {

    @Override
    public void onCreate() {
        super.onCreate();
        CrashLog.install(this);
        Integrity.warmUp(this);
    }
}
