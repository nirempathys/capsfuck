package com.capsfuck;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.IBinder;
import android.util.Log;

import java.io.FileOutputStream;

public class CapsService extends Service {
    static final String TAG = "capsfuck";
    static final String CFG = "/data/local/tmp/capsfuck.cfg";
    static final String MANIFEST = "/data/local/tmp/capsfuck.port";

    @Override
    public void onCreate() {
        super.onCreate();
        try {
            startForeground(1, notif());
        } catch (Throwable t) {
            Log.i(TAG, "fg " + t);
        }
        spawnAll();
    }

    @Override
    public int onStartCommand(Intent i, int f, int s) {
        spawnAll();
        return START_STICKY;
    }

    @Override
    public IBinder onBind(Intent i) {
        return null;
    }

    Notification notif() {
        String ch = "capsfuck";
        NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationChannel c = new NotificationChannel(ch, "solver", NotificationManager.IMPORTANCE_MIN);
            c.setShowBadge(false);
            nm.createNotificationChannel(c);
        }
        Notification.Builder b = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, ch) : new Notification.Builder(this);
        b.setContentTitle("capsfuck").setContentText("ready")
                .setSmallIcon(android.R.drawable.stat_notify_sync);
        if (Build.VERSION.SDK_INT >= 29) {
            b.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE);
        }
        return b.build();
    }

    void spawnAll() {
        new Thread(new Runnable() {
            public void run() {
                while (true) {
                    int n = readWorkers();
                    Class<?>[] cls = {Worker.class, W1.class, W2.class, W3.class, W4.class,
                            W5.class, W6.class, W7.class, W8.class, W9.class,
                            W10.class, W11.class, W12.class, W13.class, W14.class, W15.class,
                            W16.class, W17.class, W18.class, W19.class};
                    for (int i = 0; i < n && i < cls.length; i++) {
                        try {
                            Intent it = new Intent(getApplicationContext(), cls[i]);
                            if (Build.VERSION.SDK_INT >= 26) {
                                startForegroundService(it);
                            } else {
                                startService(it);
                            }
                        } catch (Throwable t) {
                            Log.i(TAG, "spawn w" + i + " " + t);
                        }
                    }
                    killStale(n);
                    manifest(n);
                    try {
                        Thread.sleep(8000);
                    } catch (Throwable t) {
                        return;
                    }
                }
            }
        }, "master").start();
    }

    int readWorkers() {
        int n = 10;
        try {
            java.io.BufferedReader r = new java.io.BufferedReader(new java.io.FileReader(CFG));
            String ln;
            while ((ln = r.readLine()) != null) {
                ln = ln.trim();
                if (ln.startsWith("workers=")) {
                    n = Math.max(1, Math.min(20, Integer.parseInt(ln.substring(8).trim())));
                }
            }
            r.close();
        } catch (Throwable t) {
        }
        return n;
    }

    void killStale(int keep) {
        try {
            java.io.BufferedReader p = new java.io.BufferedReader(
                    new java.io.FileReader("/proc/self/status"));
            String ln;
            while ((ln = p.readLine()) != null) {
                if (ln.startsWith("Pid:")) {
                    break;
                }
            }
            p.close();
        } catch (Throwable t) {
        }
        try {
            java.io.File dir = new java.io.File("/proc");
            StringBuilder mine = new StringBuilder();
            java.io.BufferedReader st = new java.io.BufferedReader(
                    new java.io.FileReader("/proc/self/cmdline"));
            mine.append(st.readLine());
            st.close();
            String base = mine.toString().split("\u0000")[0];
            String pkg = base.contains(":") ? base.split(":")[0] : base;
            for (java.io.File f : dir.listFiles()) {
                String name = f.getName();
                if (!name.matches("\\d+")) {
                    continue;
                }
                int pid = Integer.parseInt(name);
                if (pid == android.os.Process.myPid()) {
                    continue;
                }
                try {
                    java.io.BufferedReader r = new java.io.BufferedReader(
                            new java.io.FileReader("/proc/" + pid + "/cmdline"));
                    String cmd = r.readLine();
                    r.close();
                    if (cmd == null) {
                        continue;
                    }
                    if (!cmd.startsWith(pkg + ":w")) {
                        continue;
                    }
                    int idx = Integer.parseInt(cmd.substring(cmd.indexOf(":w") + 2));
                    if (idx >= keep) {
                        android.os.Process.killProcess(pid);
                        Log.i(TAG, "killed stale " + cmd + " pid " + pid);
                    }
                } catch (Throwable t) {
                }
            }
        } catch (Throwable t) {
            Log.i(TAG, "killStale " + t);
        }
    }

    java.util.List<Integer> aliveSlots() {
        java.util.TreeSet<Integer> slots = new java.util.TreeSet<Integer>();
        String pkg = getPackageName();
        java.io.File dir = new java.io.File("/proc");
        java.io.File[] all = dir.listFiles();
        if (all == null) {
            return new java.util.ArrayList<Integer>();
        }
        for (java.io.File f : all) {
            if (!f.getName().matches("\\d+")) {
                continue;
            }
            try {
                java.io.BufferedReader r = new java.io.BufferedReader(
                        new java.io.FileReader(new java.io.File(f, "cmdline")));
                String cmd = r.readLine();
                r.close();
                if (cmd == null || !cmd.startsWith(pkg + ":w")) {
                    continue;
                }
                slots.add(Integer.parseInt(cmd.substring(cmd.indexOf(":w") + 2)));
            } catch (Throwable t) {
            }
        }
        return new java.util.ArrayList<Integer>(slots);
    }

    void manifest(int n) {
        java.util.List<Integer> alive = aliveSlots();
        if (!alive.isEmpty()) {
            n = alive.size();
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < n; i++) {
            int slot = alive.size() == n ? alive.get(i) : i;
            sb.append("worker").append(i).append("=").append(Worker.BASE_PORT + slot * 2).append("\n");
        }
        sb.append("workers=").append(n).append("\n");
        sb.append("port=").append(Worker.BASE_PORT).append("\n");
        for (String p : new String[]{MANIFEST, "/sdcard/Download/capsfuck.relay"}) {
            try {
                FileOutputStream o = new FileOutputStream(p, false);
                o.write(sb.toString().getBytes());
                o.close();
            } catch (Throwable t) {
            }
        }
    }
}
