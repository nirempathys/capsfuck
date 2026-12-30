package com.capsfuck;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

public class BootReceiver extends BroadcastReceiver {
    public void onReceive(Context c, Intent i) {
        String a = i == null ? "" : String.valueOf(i.getAction());
        try {
            Intent s = new Intent(c, CapsService.class);
            if (Build.VERSION.SDK_INT >= 26) {
                c.startForegroundService(s);
            } else {
                c.startService(s);
            }
            android.util.Log.i("capsfuck", "boot " + a);
        } catch (Throwable t) {
            android.util.Log.i("capsfuck", "boot " + t);
        }
    }
}
