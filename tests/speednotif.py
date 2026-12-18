src = open('/mnt/f/Proto/android/app/src/main/java/app/rdpi/TunnelService.kt').read()

src = src.replace('import android.net.VpnService',
    'import android.net.TrafficStats\nimport android.net.VpnService')

# speed meter state + helpers, inserted after the `stopped` field
src = src.replace('''    @Volatile private var stopped = false
''', '''    @Volatile private var stopped = false

    private data class Counters(val tun: Long, val total: Long, val own: Long, val at: Long)
    private var lastCounters: Counters? = null
    private var meterStarted = false

    private fun counters(): Counters {
        var tunRx = 0L; var tunTx = 0L
        try {
            for (line in java.io.File("/proc/net/dev").readLines().drop(2)) {
                val colon = line.indexOf(':')
                if (colon < 0) continue
                if (!line.substring(0, colon).trim().startsWith("tun")) continue
                val f = line.substring(colon + 1).trim().split(Regex("\\s+"))
                tunRx += f[0].toLong(); tunTx += f[8].toLong()
            }
        } catch (_: Exception) {}
        val uid = android.os.Process.myUid()
        return Counters(
            tunRx + tunTx,
            TrafficStats.getTotalRxBytes() + TrafficStats.getTotalTxBytes(),
            TrafficStats.getUidRxBytes(uid) + TrafficStats.getUidTxBytes(uid),
            System.nanoTime()
        )
    }

    private fun speedText(now: Counters, prev: Counters): String {
        val dt = (now.at - prev.at) / 1e9
        if (dt <= 0) return ""
        val vpn = ((now.tun - prev.tun) * 8 / dt)
        val direct = (((now.total - now.own) - (prev.total - prev.own)) * 8 / dt)
        val peak = maxOf(vpn, direct)
        val div = if (peak >= 900_000) 1e6 else 1e3
        val unit = if (peak >= 900_000) "Мбит/с" else "Кбит/с"
        val f = { v: Double -> String.format(java.util.Locale("ru"), "%.1f", (v / div)).replace('.', ',') }
        return " · ↓" + f(vpn) + " · напрямую ↓" + f(maxOf(direct, 0.0)) + " " + unit
    }

    private fun meter() {
        if (stopped) return
        val now = counters()
        val prev = lastCounters
        lastCounters = now
        if (prev != null && state.value == TunnelState.UP) {
            val text = TunnelState.UP.label + speedText(now, prev)
            val stop = PendingIntent.getService(
                this, 1, Intent(this, TunnelService::class.java).setAction(STOP),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
            )
            val n = Notification.Builder(this, CHANNEL)
                .setContentTitle("R-DPI").setContentText(text)
                .setSmallIcon(R.drawable.ic_tunnel).setOngoing(true).setOnlyAlertOnce(true)
                .setContentIntent(openApp())
                .addAction(Notification.Action.Builder(null, "Отключить", stop).build())
                .build()
            getSystemService(NotificationManager::class.java).notify(NOTIFICATION, n)
        }
        main.postDelayed({ meter() }, 1500)
    }
''')

# start metering when the service starts
src = src.replace('''        state.value = TunnelState.DIALING
        startForeground(NOTIFICATION, notification(TunnelState.DIALING))''',
'''        state.value = TunnelState.DIALING
        startForeground(NOTIFICATION, notification(TunnelState.DIALING))
        if (!meterStarted) {
            meterStarted = true
            lastCounters = counters()
            main.postDelayed({ meter() }, 1500)
        }''')

open('/mnt/f/Proto/android/app/src/main/java/app/rdpi/TunnelService.kt','w').write(src)
print('speednotif ok')
