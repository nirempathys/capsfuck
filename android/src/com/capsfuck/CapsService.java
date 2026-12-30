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

    void manifest(int n) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < n; i++) {
            sb.append("worker").append(i).append("=").append(Worker.BASE_PORT + i * 2).append("\n");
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
