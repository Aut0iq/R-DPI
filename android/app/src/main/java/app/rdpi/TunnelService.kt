package app.rdpi

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.net.VpnService
import java.util.concurrent.atomic.AtomicReference
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.content.pm.PackageManager
import android.os.ParcelFileDescriptor
import android.os.SystemClock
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
    external fun tunRead(): Long
    external fun tunWritten(): Long
    external fun uploadDrops(): Long
}

enum class TunnelState(val label: String) {
    OFF("Не подключено"),
    ROUTES("Настраиваем маршруты"),
    DIALING("Устанавливаем соединение"),
    UP("Подключено"),
    RETRY("Нет ответа, повторяем"),
    ERROR("Не удалось запустить VPN");

    val active: Boolean get() = this == ROUTES || this == DIALING || this == UP || this == RETRY
}

data class TunnelMeter(val since: Long = 0, val rx: Double = 0.0, val tx: Double = 0.0)

class TunnelService : VpnService() {
    companion object {
        val state = MutableStateFlow(TunnelState.OFF)
        val traffic = MutableStateFlow(TunnelMeter())
        private const val CHANNEL = "tunnel"
        private const val NOTIFICATION = 41
        const val STOP = "app.rdpi.STOP"
        const val RECONNECT = "app.rdpi.RECONNECT"
    }

    private val main = Handler(Looper.getMainLooper())
    @Volatile private var worker: Thread? = null
    private val cancel = AtomicReference<TunnelAttempt?>()
    private var callback: ConnectivityManager.NetworkCallback? = null
    private var paths = ValidatedPaths<Network>()
    private val reconnect = Runnable {
        if (!stopped) paths.finish(cancel.get())
    }

    private fun watchNetworks() {
        val cm = getSystemService(ConnectivityManager::class.java)
        val request = NetworkRequest.Builder()
            .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
            .addCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)
            .build()
        val listener = object : ConnectivityManager.NetworkCallback() {
            private fun changed(network: Network, validated: Boolean, lost: Boolean = false) {
                if (stopped || callback !== this) return
                if (paths.update(network, validated, cancel.get(), lost)) {
                    main.removeCallbacks(reconnect)
                    main.postDelayed(reconnect, 600)
                    lastCounters = null
                    smooth.fill(0.0)
                }
            }
            override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
                changed(network, caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED))
            }
            override fun onLost(network: Network) {
                changed(network, validated = false, lost = true)
            }
        }
        try {
            cm.registerNetworkCallback(request, listener, main)
            callback = listener
        } catch (_: RuntimeException) {
            // OEM callback quota exhausted. Native timeouts still reconnect.
        }
    }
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
    private var lastDrops = 0L

    // /proc/net is sealed for untrusted apps since Android 10, so interface
    // counters come from the official per-interface TrafficStats API (31+)
    // over the networks ConnectivityManager itself reports — the transport
    // type classifies the leg, no interface-name guessing. Networks without
    // a transport we count (WiFi Aware, WiFi Direct, ePDG voice) are skipped:
    // they carry no user payload worth displaying.
    private val meterNative = NativeClient {}

    private fun counters(): Counters {
        // VPN leg is counted at the tun fd inside the core: written-back
        // bytes are the user download, kernel-routed reads are the upload.
        // No system API is involved at all, so vendor accounting quirks
        // cannot reach it. Process-local counters reset with the process;
        // the meter state dies with it too, so deltas stay consistent.
        val rx = meterNative.tunWritten()
        val tx = meterNative.tunRead()
        var prx = 0L; var ptx = 0L
        if (Build.VERSION.SDK_INT >= 31) try {
            val cm = getSystemService(android.net.ConnectivityManager::class.java)
            for (net in cm.allNetworks) {
                val caps = cm.getNetworkCapabilities(net) ?: continue
                if (caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_VPN)) continue
                if (!caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_WIFI) &&
                    !caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_CELLULAR) &&
                    !caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_ETHERNET)) continue
                val iface = cm.getLinkProperties(net)?.interfaceName ?: continue
                val irx = android.net.TrafficStats.getRxBytes(iface)
                val itx = android.net.TrafficStats.getTxBytes(iface)
                if (irx < 0 || itx < 0) continue
                prx += irx; ptx += itx
            }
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
        traffic.value = traffic.value.copy(rx = smooth[0], tx = smooth[1])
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
        val dropped = meterNative.uploadDrops()
        if (dropped > lastDrops) {
            android.util.Log.i("rdpi", "upload_queue_drops=${dropped - lastDrops}")
            lastDrops = dropped
        }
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

    private fun update(status: TunnelState, since: Long = 0L) {
        val source = Thread.currentThread()
        main.post {
            if (worker === source && !stopped && state.value != status) {
                lastCounters = null
                smooth.fill(0.0)
                traffic.value = if (status == TunnelState.UP)
                    TunnelMeter(since) else TunnelMeter()
                state.value = status
                getSystemService(NotificationManager::class.java).notify(NOTIFICATION, notification(status))
            }
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == RECONNECT) {
            // Only interrupt the session the user actually saw. Keep the
            // established VPN and all of its DIRECT/DNS rules installed.
            if (worker?.isAlive != true || stopped) {
                stopSelf(startId)
            } else if (state.value == TunnelState.UP) {
                cancel.get()?.restartIfReady(intent.getLongExtra("since", -1))
            }
            return START_NOT_STICKY
        }
        if (intent?.action == STOP) {
            // stopService/stopSelf alone cannot destroy a service while the system
            // holds the VPN binding, so teardown must not wait for onDestroy.
            shutdown()
            stopSelf()
            return START_NOT_STICKY
        }
        if (!stopped && worker?.isAlive == true) return START_NOT_STICKY
        stopped = false
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(CHANNEL, "VPN", NotificationManager.IMPORTANCE_LOW)
        )
        ClientAddress.starting(this)
        state.value = TunnelState.ROUTES
        startForeground(NOTIFICATION, notification(TunnelState.ROUTES))
        meterGen++
        lastDrops = meterNative.uploadDrops()
        lastCounters = counters()
        val gen = meterGen
        main.postDelayed({ meter(gen) }, 1500)
        watchNetworks()
        worker = thread(name = "rdpi-vpn", start = false) {
            try {
                if (!stopped && worker === Thread.currentThread()) tunnel()
            } catch (_: InterruptedException) {
                // Stopped while waiting to reconnect.
            } catch (_: Exception) {
                failed()
            } catch (_: LinkageError) {
                failed()
            }
        }
        worker!!.start()
        return START_NOT_STICKY
    }

    private fun failed() {
        val source = Thread.currentThread()
        main.post {
            if (worker === source && !stopped) {
                state.value = TunnelState.ERROR
                shutdown()
                stopSelf()
            }
        }
    }

    private fun tunnel() {
        val preparing = SystemClock.elapsedRealtime()
        val profile = requireNotNull(Vault(this).profile())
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
        val ipv6 = Vault(this).ipv6()
        val client6 = "fd77:9::%x:%x".format(clientIp ushr 16, clientIp and 0xffff)
        val builder = Builder().setSession("R-DPI").setMtu(1280)
            .addAddress(clientAddress, 32)
            .addRoute("0.0.0.0", 0)
            .addDnsServer("1.1.1.1").addDnsServer("9.9.9.9")
            .setBlocking(false).setConfigureIntent(openApp())
        // Always capture both families before applying DIRECT exceptions.
        // Without IPv6 egress no tunnel IPv6 source is assigned. Only the
        // derived client6 source is ever admitted by the native TUN filter.
        builder.addRoute("::", 0)
        if (ipv6) builder.addAddress(client6, 64)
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
            for (prefix in split.cidrs) {
                builder.excludeRoute(prefix)
                count++
            }
            for (cc in split.countries) {
                for (prefix in Split.zone(this, cc, false)) { builder.excludeRoute(prefix); count++ }
                for (prefix in Split.zone(this, cc, true)) { builder.excludeRoute(prefix); count++ }
            }
            android.util.Log.i("rdpi", "split: $count excluded routes prepared in " +
                ((System.nanoTime() - started) / 1_000_000) + "ms")
        }
        // More-specific DNS routes win even when a DIRECT country includes
        // a configured resolver.
        builder.addRoute("1.1.1.1", 32).addRoute("9.9.9.9", 32)
        // The opening address lookup can overlap local route preparation.
        // Finish it before Android changes the physical default route.
        ClientAddress.beforeTunnel(SystemClock.elapsedRealtime() - preparing)
        val current = Thread.currentThread()
        if (stopped || current !== worker) return
        val installing = SystemClock.elapsedRealtime()
        val tun = builder.establish()
        requireNotNull(tun).use { device ->
            android.util.Log.i("rdpi", "prepare_ms=${installing - preparing} establish_ms=${SystemClock.elapsedRealtime() - installing}")
            update(TunnelState.DIALING)
            while (!stopped && current === worker) {
                val (reader, writer) = ParcelFileDescriptor.createPipe()
                val attempt = TunnelAttempt { writer.close() }
                try {
                    if (!cancel.compareAndSet(null, attempt) || stopped || current !== worker) return
                    val dialing = SystemClock.elapsedRealtime()
                    val native = NativeClient {
                        val now = SystemClock.elapsedRealtime()
                        attempt.markReady(now)
                        android.util.Log.i("rdpi", "ready_ms=${now - dialing}")
                        update(TunnelState.UP, now)
                    }
                    val stopFd = reader.fd
                    val result = try {
                        if (tcpMode) {
                            dialTcp(profile, reader).use { transport ->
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
                    catch (_: ErrnoException) { 3 }
                    if (stopped || current !== worker) return
                    check(result >= 0)
                    update(if (attempt.manualRestart) TunnelState.DIALING else TunnelState.RETRY)
                    if (result != 0) attempt.awaitRetry(SystemClock.elapsedRealtime())
                } finally {
                    cancel.compareAndSet(attempt, null)
                    reader.use { attempt.close() }
                }
            }
        }
    }

    // A connected TCP socket the VPN itself cannot capture. Nonblocking connect
    // with a bounded wait keeps the stop button responsive on dead routes.
    private fun dialTcp(profile: Profile, stop: ParcelFileDescriptor): ParcelFileDescriptor {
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
            }, StructPollfd().apply {
                this.fd = stop.fileDescriptor
                events = OsConstants.POLLIN.toShort()
            })
            if (Os.poll(polls, 8000) <= 0 || polls[1].revents.toInt() != 0) throw IOException("Connection timed out")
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
        traffic.value = TunnelMeter()
        main.removeCallbacks(reconnect)
        paths = ValidatedPaths()
        callback?.let { listener ->
            runCatching { getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(listener) }
        }
        callback = null
        cancel.getAndSet(null)?.close()
        worker?.interrupt()
        if (state.value != TunnelState.ERROR) state.value = TunnelState.OFF
        stopForeground(STOP_FOREGROUND_REMOVE)
    }

    override fun onRevoke() {
        main.post { shutdown(); stopSelf() }
    }

    override fun onDestroy() {
        shutdown()
        super.onDestroy()
    }
}
