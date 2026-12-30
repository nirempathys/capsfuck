package com.capsfuck;

import android.net.LocalSocket;
import android.net.LocalSocketAddress;

import java.io.InputStream;
import java.io.OutputStream;
import java.net.Socket;

public class Relay extends Thread {
    final Socket c;
    final Worker w;

    Relay(Socket s, Worker w) {
        this.c = s;
        this.w = w;
        setDaemon(true);
    }

    public void run() {
        LocalSocket l = null;
        try {
            l = new LocalSocket();
            l.connect(new LocalSocketAddress(w.sockPath));
            pump(c.getInputStream(), l.getOutputStream());
            pump(l.getInputStream(), c.getOutputStream());
            while (!c.isClosed()) {
                Thread.sleep(200);
            }
        } catch (Throwable t) {
            Worker.log("relay " + t);
        } finally {
            try {
                if (l != null) l.close();
            } catch (Throwable t) {
            }
            try {
                c.close();
            } catch (Throwable t) {
            }
        }
    }

    void pump(final InputStream in, final OutputStream out) {
        Thread t = new Thread(new Runnable() {
            public void run() {
                byte[] b = new byte[16384];
                try {
                    while (true) {
                        int n = in.read(b);
                        if (n < 0) break;
                        out.write(b, 0, n);
                        out.flush();
                    }
                } catch (Throwable e) {
                }
            }
        });
        t.setDaemon(true);
        t.start();
    }
}
