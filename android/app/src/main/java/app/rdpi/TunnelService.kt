package app.rdpi

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.net.VpnService
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.content.pm.PackageManager
import android.os.ParcelFileDescriptor
import android.system.ErrnoException
import android.system.Os
import android.system.OsConstants
import android.system.StructPollfd
import java.io.IOException
import java.net.DatagramSocket
import java.net.InetSocketAddress
import kotlin.concurrent.thread
import kotlinx.coroutines.flow.MutableStateFlow

class NativeClient(private val ready: () -> Unit) {
    companion object { init { System.loadLibrary("rdpi_jni") } }
    fun onReady() = ready()
    external fun run(tun: Int, transport: Int, cancel: Int, clientIp: Int, key: ByteArray, tcp: Int, sni: String): Int
}

enum class TunnelState(val label: String) {
    OFF("Не подключено"),
    DIALING("Устанавливаем соединение"),
    UP("Подключено"),
    RETRY("Нет ответа, повторяем"),
    ERROR("Не удалось запустить VPN");

    val active: Boolean get() = this == DIALING || this == UP || this == RETRY
}

class TunnelService : VpnService() {
    companion object {
        val state = MutableStateFlow(TunnelState.OFF)
        private const val CHANNEL = "tunnel"
        private const val NOTIFICATION = 41
        const val STOP = "app.rdpi.STOP"
    }

    private val main = Handler(Looper.getMainLooper())
    private var worker: Thread? = null
    private var cancel: ParcelFileDescriptor? = null
    @Volatile private var stopped = false

    // tun RX/TX are kernel-side counters: RX is what the app injected back
    // (user download), TX is what the kernel routed into the tunnel (upload).
    // The direct shoulder is physical interfaces minus this app's own uid:
    // everything physical that is not the VPN outer transport is bypass
    // traffic (split rules, disallowed apps). Both are monotonic counters
    // since boot sampled in the same tick, so the delta subtraction is exact;
    // per-cpu accounting batching only jitters and is absorbed by the EMA.
    // Below API 31 there is no per-interface stats API left to an app, so the
    // meter simply reads zeros — acceptable, split tunneling needs 33 anyway.
    private data class Counters(
        val rx: Long, val tx: Long,
        val prx: Long, val ptx: Long,
        val ownRx: Long, val ownTx: Long,
        val at: Long
    )
    private var lastCounters: Counters? = null
    private val smooth = DoubleArray(4)
    private var meterGen = 0

    // /proc/net is sealed for untrusted apps since Android 10, so interface
    // counters come from the official per-interface TrafficStats API (31+)
    // over the networks ConnectivityManager itself reports — the transport
    // type classifies the leg, no interface-name guessing. Networks without
    // a transport we count (WiFi Aware, WiFi Direct, ePDG voice) are skipped:
    // they carry no user payload worth displaying.
    private var meterDiag = 0

    private fun counters(): Counters {
        var rx = 0L; var tx = 0L
        var prx = 0L; var ptx = 0L
        val diag = ++meterDiag % 10 == 1
        val seen = StringBuilder()
        if (Build.VERSION.SDK_INT >= 31) try {
            var vpnSeen = false
            val cm = getSystemService(android.net.ConnectivityManager::class.java)
            for (net in cm.allNetworks) {
                val caps = cm.getNetworkCapabilities(net) ?: continue
                val iface = cm.getLinkProperties(net)?.interfaceName ?: continue
                val irx = android.net.TrafficStats.getRxBytes(iface)
                val itx = android.net.TrafficStats.getTxBytes(iface)
                if (irx < 0 || itx < 0) continue
                if (diag) seen.append("net:").append(iface).append(" rx=").append(irx).append(if (caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_VPN)) " vpn" else " phys").append(' ')
                if (caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_VPN)) {
                    vpnSeen = true
                    rx += irx; tx += itx
                } else if (caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_WIFI) ||
                    caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_CELLULAR) ||
                    caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_ETHERNET)) {
                    prx += irx; ptx += itx
                }
            }
            // The system's own VPN network is hidden from the VPN provider
            // app in allNetworks, so the tunnel leg falls back to a blind
            // probe of the well-known tun names netd accounts bytes under.
            if (!vpnSeen) {
                for (i in 0..3) {
                    val irx = android.net.TrafficStats.getRxBytes("tun" + i)
                    val itx = android.net.TrafficStats.getTxBytes("tun" + i)
                    if (diag) seen.append("probe:tun").append(i).append(" rx=").append(irx).append(' ')
                    if (irx >= 0 && itx >= 0) { rx += irx; tx += itx }
                }
            }
            if (diag) android.util.Log.i("rdpi-meter", seen.toString())
        } catch (_: Exception) {
            // Metering is a nicety; it must never take the tunnel down.
        }
        val uid = android.os.Process.myUid()
        val ownRx = android.net.TrafficStats.getUidRxBytes(uid)
        val ownTx = android.net.TrafficStats.getUidTxBytes(uid)
        return Counters(
            rx, tx, prx, ptx,
            if (ownRx < 0) 0 else ownRx, if (ownTx < 0) 0 else ownTx,
            System.nanoTime()
        )
    }

    private fun speedText(now: Counters, prev: Counters): String {
        val dt = (now.at - prev.at) / 1e9
        if (dt <= 0) return ""
        // EMA over the 1.5 s samples: kills single-sample jitter, stays
        // responsive to real speedtest-scale changes within seconds.
        // Negative subtraction jitter clamps to zero: speed cannot be negative.
        val raw = doubleArrayOf(
            (now.rx - prev.rx) * 8 / dt,
            (now.tx - prev.tx) * 8 / dt,
            ((now.prx - prev.prx) - (now.ownRx - prev.ownRx)) * 8 / dt,
            ((now.ptx - prev.ptx) - (now.ownTx - prev.ownTx)) * 8 / dt
        )
        for (i in 0..3) {
            val sample = if (raw[i] > 0) raw[i] else 0.0
            smooth[i] = if (smooth[i] == 0.0) sample else smooth[i] * 0.5 + sample * 0.5
        }
        val peak = smooth.max()
        val div = if (peak >= 900_000) 1e6 else 1e3
        val unit = if (peak >= 900_000) "Мбит/с" else "Кбит/с"
        val f = { v: Double -> String.format(java.util.Locale("ru"), "%.1f", (v / div)).replace('.', ',') }
        return " · VPN ↓" + f(smooth[0]) + " ↑" + f(smooth[1]) +
            " · напр. ↓" + f(smooth[2]) + " ↑" + f(smooth[3]) + " " + unit
    }

    // Generation tag: a stop/start cycle on the same service instance must
    // retire the old meter chain exactly once — without it a quick off/on
    // either killed metering for good or ran two chains at once.
    private fun meter(gen: Int) {
        if (stopped || gen != meterGen) return
        val now = counters()
        val prev = lastCounters
        lastCounters = now
        if (prev != null && state.value == TunnelState.UP) {
            val text = TunnelState.UP.label + speedText(now, prev)
            getSystemService(NotificationManager::class.java)
                .notify(NOTIFICATION, notification(TunnelState.UP, text))
        }
        main.postDelayed({ meter(gen) }, 1500)
    }

    private fun openApp() = PendingIntent.getActivity(
        this, 0, Intent(this, MainActivity::class.java),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
    )

    private fun notification(status: TunnelState, text: String = status.label): Notification {
        val stop = PendingIntent.getService(
            this, 1, Intent(this, TunnelService::class.java).setAction(STOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        return Notification.Builder(this, CHANNEL)
            .setContentTitle("R-DPI").setContentText(text)
            .setSmallIcon(R.drawable.ic_tunnel).setOngoing(true).setOnlyAlertOnce(true)
            .setContentIntent(openApp())
            .addAction(Notification.Action.Builder(null, "Отключить", stop).build())
            .build()
    }

    private fun update(status: TunnelState) {
        main.post {
            if (!stopped && state.value != status) {
                state.value = status
                getSystemService(NotificationManager::class.java).notify(NOTIFICATION, notification(status))
            }
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == STOP) {
            // stopService/stopSelf alone cannot destroy a service while the system
            // holds the VPN binding, so teardown must not wait for onDestroy.
            shutdown()
            stopSelf()
            return START_NOT_STICKY
        }
        if (worker?.isAlive == true) return START_NOT_STICKY
        stopped = false
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(CHANNEL, "VPN", NotificationManager.IMPORTANCE_LOW)
        )
        state.value = TunnelState.DIALING
        startForeground(NOTIFICATION, notification(TunnelState.DIALING))
        meterGen++
        lastCounters = counters()
        val gen = meterGen
        main.postDelayed({ meter(gen) }, 1500)
        val pipe = ParcelFileDescriptor.createPipe()
        cancel = pipe[1]
        worker = thread(name = "rdpi-vpn") {
            try {
                pipe[0].use { reader -> tunnel(reader.fd) }
            } catch (_: InterruptedException) {
                // Stopped while waiting to reconnect.
            } catch (_: Exception) {
                failed()
            } catch (_: LinkageError) {
                failed()
            }
        }
        return START_NOT_STICKY
    }

    private fun failed() {
        main.post {
            if (!stopped) {
                state.value = TunnelState.ERROR
                stopSelf()
            }
        }
    }

    private fun tunnel(stopFd: Int) {
        val profile = requireNotNull(Vault(this).profile())
        val native = NativeClient { update(TunnelState.UP) }
        // The key embeds the UDP inside address (10.77.0.2 per Provisioner);
        // the TCP exit lives one subnet up on rdpi1, and +0x100 carries the
        // address there exactly (10.77.0.2 -> 10.77.1.2). nft forwarding on
        // the server pins both addresses, so a hand-made key that already
        // embeds the TCP address breaks the return path in TCP mode.
        val tcpMode = profile.tcp || profile.mask != null
        val clientIp = if (tcpMode) profile.clientIp + 0x100 else profile.clientIp
        val clientAddress = if (tcpMode) {
            "${clientIp ushr 24}.${clientIp ushr 16 and 255}.${clientIp ushr 8 and 255}.${clientIp and 255}"
        } else profile.address
        // Tunnel IPv6 mirrors the core derivation fd77:9::<v4 hex> so both
        // tunnel ends and the validator agree without extra configuration.
        val client6 = "fd77:9::%x:%x".format(clientIp ushr 16, clientIp and 0xffff)
        val builder = Builder().setSession("R-DPI").setMtu(1280)
            .addAddress(clientAddress, 32)
            .addRoute("0.0.0.0", 0)
            .addAddress(client6, 64)
            .addRoute("::", 0)
            .addDnsServer("1.1.1.1").addDnsServer("9.9.9.9")
            .setBlocking(false).setConfigureIntent(openApp())
        for (pkg in Vault(this).excluded()) {
            try {
                builder.addDisallowedApplication(pkg)
            } catch (_: PackageManager.NameNotFoundException) {
                // Uninstalled since the choice was made.
            }
        }
        val splitText = Vault(this).split()
        if (splitText.isNotBlank()) {
            // Route exclusion needs API 33; below that the only honest answer
            // is to refuse rather than silently tunnel what the user asked
            // to keep direct.
            check(Build.VERSION.SDK_INT >= 33) { "Split tunneling needs Android 13 or newer" }
            val split = Split.parse(splitText) { cc ->
                runCatching { assets.open("geoip/$cc-v4.zone").close() }.isSuccess
            }
            val started = System.nanoTime()
            var count = 0
            for (prefix in split.cidrs) { builder.excludeRoute(prefix); count++ }
            for (cc in split.countries) {
                for (prefix in Split.zone(this, cc, false)) { builder.excludeRoute(prefix); count++ }
                for (prefix in Split.zone(this, cc, true)) { builder.excludeRoute(prefix); count++ }
            }
            android.util.Log.i("rdpi", "split: $count excluded routes prepared in " +
                ((System.nanoTime() - started) / 1_000_000) + "ms")
        }
        val tun = builder.establish()
        requireNotNull(tun).use { device ->
            while (!stopped) {
                val result = try {
                    if (tcpMode) {
                        dialTcp(profile).use { transport ->
                            native.run(device.fd, transport.fd, stopFd, clientIp, profile.key, 1, profile.mask ?: "")
                        }
                    } else {
                        DatagramSocket(0).use { socket ->
                            check(protect(socket)) { "Cannot protect VPN transport" }
                            socket.connect(InetSocketAddress(profile.entry, profile.port))
                            ParcelFileDescriptor.fromDatagramSocket(socket).use { udp ->
                                native.run(device.fd, udp.fd, stopFd, clientIp, profile.key, 0, "")
                            }
                        }
                    }
                } catch (_: IOException) { 3 }
                if (stopped || result == 0) return
                check(result > 0)
                update(TunnelState.RETRY)
                Thread.sleep(1800)
            }
        }
    }

    // A connected TCP socket the VPN itself cannot capture. Nonblocking connect
    // with a bounded wait keeps the stop button responsive on dead routes.
    private fun dialTcp(profile: Profile): ParcelFileDescriptor {
        val fd = Os.socket(OsConstants.AF_INET, OsConstants.SOCK_STREAM, 0)
        val dup = try {
            ParcelFileDescriptor.dup(fd)
        } catch (e: Exception) {
            Os.close(fd)
            throw e
        }
        try {
            check(protect(dup.fd)) { "Cannot protect VPN transport" }
            val flags = Os.fcntlInt(fd, OsConstants.F_GETFL, 0)
            Os.fcntlInt(fd, OsConstants.F_SETFL, flags or OsConstants.O_NONBLOCK)
            try {
                Os.connect(fd, InetSocketAddress(profile.entry, profile.port))
            } catch (e: ErrnoException) {
                if (e.errno != OsConstants.EINPROGRESS) throw IOException(e)
            }
            val polls = arrayOf(StructPollfd().apply {
                this.fd = fd
                events = OsConstants.POLLOUT.toShort()
            })
            if (Os.poll(polls, 8000) <= 0) throw IOException("Connection timed out")
            try {
                Os.getpeername(fd)
            } catch (e: ErrnoException) {
                throw IOException("Connect failed: errno ${e.errno}")
            }
            Os.close(fd)
            return dup
        } catch (e: Exception) {
            dup.close()
            runCatching { Os.close(fd) }
            throw e
        }
    }

    private fun shutdown() {
        stopped = true
        cancel?.close()
        cancel = null
        worker?.interrupt()
        if (state.value != TunnelState.ERROR) state.value = TunnelState.OFF
        stopForeground(STOP_FOREGROUND_REMOVE)
    }

    override fun onRevoke() {
        shutdown()
        stopSelf()
    }

    override fun onDestroy() {
        shutdown()
        super.onDestroy()
    }
}
