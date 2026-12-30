package com.capsfuck;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.Process;
import android.util.Log;
import android.view.Gravity;
import android.view.WindowManager;
import android.webkit.WebSettings;
import android.webkit.WebView;

import java.io.FileOutputStream;

public class Worker extends Service {
    static final String TAG = "capsfuck";
    static final int BASE_PORT = 20271;
    static final String CFG = "/data/local/tmp/capsfuck.cfg";

    int idx;
    String sockPath;
    int port;
    WebView web;

    final Handler ui = new Handler(Looper.getMainLooper());
    WindowManager wm;
    volatile boolean booted;
    int gw = 180, gh = 320, gx = 0, gy = 0;
    float galpha = 0.01f;

    @Override
    protected void attachBaseContext(Context base) {
        super.attachBaseContext(base);
        if (Build.VERSION.SDK_INT >= 28) {
            try {
                WebView.setDataDirectorySuffix("w" + idx());
            } catch (Throwable t) {
            }
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        idx = idx();
        try {
            startForeground(1, notif());
        } catch (Throwable t) {
            log("fg " + t);
        }
        boot();
    }

    @Override
    public int onStartCommand(Intent i, int f, int s) {
        boot();
        return START_STICKY;
    }

    @Override
    public IBinder onBind(Intent i) {
        return null;
    }

    int idx() {
        return 0;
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
        b.setContentTitle("capsfuck " + idx).setContentText("ready")
                .setSmallIcon(android.R.drawable.stat_notify_sync);
        if (Build.VERSION.SDK_INT >= 29) {
            b.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE);
        }
        return b.build();
    }

    void boot() {
        if (booted) {
            return;
        }
        booted = true;
        if (Build.VERSION.SDK_INT >= 19) {
            WebView.setWebContentsDebuggingEnabled(true);
        }
        loadCfg();
        ui.post(new Runnable() {
            public void run() {
                wm = (WindowManager) getSystemService(Context.WINDOW_SERVICE);
                spawn();
            }
        });
        new Thread(new Runnable() {
            public void run() {
                while (true) {
                    try {
                        listen();
                    } catch (Throwable t) {
                        log("listen " + t);
                    }
                    sleep(600);
                }
            }
        }, "relay").start();
        new Thread(new Runnable() {
            public void run() {
                while (true) {
                    sleep(5000);
                    ui.post(new Runnable() {
                        public void run() {
                            if (web == null) {
                                spawn();
                            }
                            prune();
                            heartbeat();
                            writeInfo();
                        }
                    });
                }
            }
        }, "dog").start();
    }

    @Override
    public void onDestroy() {
        try {
            if (web != null) {
                if (wm != null) {
                    try {
                        wm.removeView(web);
                    } catch (Throwable t) {
                    }
                }
                web.stopLoading();
                web.loadUrl("about:blank");
                web.clearHistory();
                web.removeAllViews();
                web.destroy();
                web = null;
            }
        } catch (Throwable t) {
            log("destroy " + t);
        }
        try {
            stopForeground(true);
        } catch (Throwable t) {
        }
        super.onDestroy();
        Process.killProcess(Process.myPid());
    }

    void loadCfg() {
        try {
            java.io.BufferedReader r = new java.io.BufferedReader(new java.io.FileReader(CFG));
            String ln;
            while ((ln = r.readLine()) != null) {
                ln = ln.trim();
                int eq = ln.indexOf('=');
                if (eq < 0) {
                    continue;
                }
                String k = ln.substring(0, eq).trim();
                String v = ln.substring(eq + 1).trim();
                if (k.equals("w")) {
                    gw = Integer.parseInt(v);
                } else if (k.equals("h")) {
                    gh = Integer.parseInt(v);
                } else if (k.equals("alpha")) {
                    galpha = Float.parseFloat(v);
                }
            }
            r.close();
        } catch (Throwable t) {
        }
    }

    void sleep(long ms) {
        try {
            Thread.sleep(ms);
        } catch (Throwable t) {
        }
    }

    void spawn() {
        try {
            web = new WebView(getApplicationContext());
            WebSettings s = web.getSettings();
            s.setJavaScriptEnabled(true);
            s.setDomStorageEnabled(true);
            s.setDatabaseEnabled(true);
            s.setMediaPlaybackRequiresUserGesture(false);
            s.setSupportMultipleWindows(false);
            web.setBackgroundColor(Color.WHITE);
            s.setGeolocationEnabled(false);
            s.setAllowFileAccess(false);
            s.setAllowContentAccess(false);
            s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
            s.setTextZoom(100);
            web.setLayerType(android.view.View.LAYER_TYPE_NONE, null);
            try {
                web.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, false);
            } catch (Throwable t) {
            }
            WindowManager.LayoutParams lp = new WindowManager.LayoutParams(
                    gw, gh,
                    WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                            | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                            | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
                    PixelFormat.TRANSLUCENT);
            lp.gravity = Gravity.TOP | Gravity.LEFT;
            lp.x = gx;
            lp.y = gy;
            lp.alpha = galpha;
            wm.addView(web, lp);
            web.loadUrl("about:blank");
            sockPath = "webview_devtools_remote_" + android.os.Process.myPid();
            writeInfo();
            log("w" + idx + " up pid " + android.os.Process.myPid() + " @" + gw + "x" + gh);
        } catch (Throwable t) {
            log("spawn " + t);
        }
    }

    volatile long lastPong = System.currentTimeMillis();
    volatile long lastPing = 0L;

    void heartbeat() {
        // Ask the renderer whether it is alive. An unresponsive renderer stays
        // unusable forever, so restart the process and let the supervisor
        // respawn a clean one.
        long now = System.currentTimeMillis();
        if (now - lastPong > 75000L) {
            log("w" + idx + " renderer unresponsive for " + (now - lastPong) + "ms, restarting");
            try {
                Process.killProcess(Process.myPid());
            } catch (Throwable t) {
            }
            return;
        }
        if (now - lastPing < 15000L || web == null) {
            return;
        }
        lastPing = now;
        try {
            web.evaluateJavascript("1", new android.webkit.ValueCallback<String>() {
                public void onReceiveValue(String v) {
                    lastPong = System.currentTimeMillis();
                }
            });
        } catch (Throwable t) {
            log("w" + idx + " ping failed " + t);
        }
    }

    void prune() {
        try {
            if (web != null && web.getUrl() != null
                    && !web.getUrl().startsWith("about:")) {
                return;
            }
            if (web != null) {
                web.loadUrl("about:blank");
                web.clearHistory();
            }
        } catch (Throwable t) {
            log("prune " + t);
        }
    }

    void listen() throws Exception {
        java.net.ServerSocket ss = new java.net.ServerSocket(BASE_PORT + idx * 2);
        port = ss.getLocalPort();
        sockPath = "webview_devtools_remote_" + android.os.Process.myPid();
        writeInfo();
        log("w" + idx + " listen " + port);
        while (true) {
            new Relay(ss.accept(), this).start();
        }
    }

    void writeInfo() {
        String body = "port=" + port + "\nworker=" + idx + "\nsocket=" + sockPath
                + "\npid=" + android.os.Process.myPid() + "\n";
        try {
            FileOutputStream o = new FileOutputStream("/data/local/tmp/capsfuck.w" + idx, false);
            o.write(body.getBytes());
            o.close();
        } catch (Throwable t) {
        }
    }

    static void log(String s) {
        Log.i(TAG, s);
    }
}
