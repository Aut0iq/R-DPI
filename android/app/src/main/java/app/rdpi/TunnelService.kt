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
import java.net.SocketTimeoutException
import kotlin.concurrent.thread
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class NativeClient(private val ready: () -> Unit) {
    companion object { init { System.loadLibrary("rdpi_jni") } }
    fun onReady() = ready()
    external fun run(tun: Int, transport: Int, cancel: Int, clientIp: Int, key: ByteArray, tcp: Int, sni: String): Int
    external fun tunRead(): Long
    external fun tunWritten(): Long
    external fun uploadTotals(): LongArray?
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
        // Android may still be establishing the previous service's VPN.
        // Serialize workers across service instances, off the main thread.
        private val tunnelLock = Any()
        val state = MutableStateFlow(TunnelState.OFF)
        val traffic = MutableStateFlow(TunnelMeter())
        internal val upload = MutableStateFlow<UploadStats?>(null)
        internal val uploadMarker = MutableStateFlow<UploadStats?>(null)
        internal val timings = MutableStateFlow<ConnectionTimings?>(null)
        private const val REQUESTED = "app.rdpi.REQUESTED"
        internal fun startIntent(context: android.content.Context) =
            Intent(context, TunnelService::class.java)
                .putExtra(REQUESTED, SystemClock.elapsedRealtime())
        private const val CHANNEL = "tunnel"
        private const val NOTIFICATION = 41
        const val STOP = "app.rdpi.STOP"
        const val RECONNECT = "app.rdpi.RECONNECT"
    }

    private val main = Handler(Looper.getMainLooper())
    @Volatile private var worker: Thread? = null
    private val cancel = AtomicReference<TunnelAttempt?>()
    private var callback: ConnectivityManager.NetworkCallback? = null
    private var defaultListener: ConnectivityManager.NetworkCallback? = null
    private val expireObserver = Runnable { stopDefaultObserver() }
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
                    // TUN totals continue across a handover. Only physical
                    // counters may now be from another set of interfaces.
                    networkGeneration++
                    smooth.fill(0.0, 2, 4)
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

    // Observe the default network for our UID after establish(). This is
    // independent of READY and never delays forwarding or triggers a retry.
    private fun observeDefaultVpn(startedAt: Long) {
        stopDefaultObserver()
        val manager = getSystemService(ConnectivityManager::class.java)
        val listener = object : ConnectivityManager.NetworkCallback() {
            override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
                if (stopped || defaultListener !== this) return
                if (!caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) return
                val elapsed = SystemClock.elapsedRealtime() - startedAt
                timings.value = timings.value?.copy(defaultVpnMs = elapsed)
                android.util.Log.i("rdpi", "vpn_default_ms=$elapsed")
                stopDefaultObserver()
            }
        }
        try {
            manager.registerDefaultNetworkCallback(listener, main)
            defaultListener = listener
            main.postDelayed(expireObserver, 15_000L)
        } catch (_: RuntimeException) {
            // Diagnostics are optional. Handover callbacks take priority.
        }
    }

    private fun stopDefaultObserver() {
        main.removeCallbacks(expireObserver)
        val listener = defaultListener ?: return
        defaultListener = null
        runCatching {
            getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(listener)
        }
    }

    // The bypass figure is an estimate. Physical and UID counters are read
    // at slightly different times and may be unsupported on a device.
    private data class Physical(
        val interfaces: Set<String>,
        val rx: Long, val tx: Long,
        val ownRx: Long, val ownTx: Long,
    )

    private data class Counters(
        val rx: Long, val tx: Long,
        val physical: Physical?,
        val at: Long
    )
    private var lastCounters: Counters? = null
    private var networkGeneration = 0L
    private val smooth = DoubleArray(4)
    private val meterScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var meterJob: Job? = null
    private var uploadStart: LongArray? = null

    // /proc/net is sealed for untrusted apps since Android 10, so interface
    // counters come from the official per-interface TrafficStats API (31+)
    // over the networks ConnectivityManager itself reports — the transport
    // type classifies the leg, no interface-name guessing. Networks without
    // a transport we count (WiFi Aware, WiFi Direct, ePDG voice) are skipped:
    // they carry no user payload worth displaying.
    // Load the bundled JNI library on the VPN worker, inside its error
    // boundary. Constructing the service must not load it on the main thread.
    private val meterNative by lazy { NativeClient {} }

    private fun counters(): Counters {
        // VPN leg is counted at the tun fd inside the core: written-back
        // bytes are the user download, kernel-routed reads are the upload.
        // No system API is involved at all, so vendor accounting quirks
        // cannot reach it. Process-local counters reset with the process;
        // the meter state dies with it too, so deltas stay consistent.
        val rx = meterNative.tunWritten()
        val tx = meterNative.tunRead()
        val at = System.nanoTime()
        val physical = try {
            physicalCounters()
        } catch (_: RuntimeException) {
            null
        }
        return Counters(rx, tx, physical, at)
    }

    private fun physicalCounters(): Physical? {
        if (Build.VERSION.SDK_INT < 31) return null
        val interfaces = mutableSetOf<String>()
        val cm = getSystemService(ConnectivityManager::class.java)
        var rx = 0L
        var tx = 0L
        for (net in cm.allNetworks) {
            val caps = cm.getNetworkCapabilities(net) ?: continue
            if (caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) continue
            if (!caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) &&
                !caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) &&
                !caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)) continue
            val iface = cm.getLinkProperties(net)?.interfaceName ?: return null
            if (!interfaces.add(iface)) continue
            val irx = android.net.TrafficStats.getRxBytes(iface)
            val itx = android.net.TrafficStats.getTxBytes(iface)
            if (irx < 0 || itx < 0) return null
            rx += irx
            tx += itx
        }
        if (interfaces.isEmpty()) return null
        val uid = android.os.Process.myUid()
        val ownRx = android.net.TrafficStats.getUidRxBytes(uid)
        val ownTx = android.net.TrafficStats.getUidTxBytes(uid)
        if (ownRx < 0 || ownTx < 0) return null
        return Physical(interfaces, rx, tx, ownRx, ownTx)
    }

    private fun speedText(now: Counters, prev: Counters): String {
        val dt = (now.at - prev.at) / 1e9
        if (dt <= 0) return ""
        // EMA over the 1.5 s samples: kills single-sample jitter, stays
        // responsive to real speedtest-scale changes within seconds.
        // Negative subtraction jitter clamps to zero: speed cannot be negative.
        val raw = doubleArrayOf((now.rx - prev.rx) * 8 / dt, (now.tx - prev.tx) * 8 / dt, 0.0, 0.0)
        val a = prev.physical
        val b = now.physical
        val hasPhysical = if (a != null && b != null && a.interfaces == b.interfaces &&
            b.rx >= a.rx && b.tx >= a.tx && b.ownRx >= a.ownRx && b.ownTx >= a.ownTx) {
            raw[2] = ((b.rx - a.rx) - (b.ownRx - a.ownRx)) * 8 / dt
            raw[3] = ((b.tx - a.tx) - (b.ownTx - a.ownTx)) * 8 / dt
            true
        } else {
            smooth.fill(0.0, 2, 4)
            false
        }
        for (i in raw.indices) {
            val sample = if (raw[i] > 0) raw[i] else 0.0
            smooth[i] = if (smooth[i] == 0.0) sample else smooth[i] * 0.5 + sample * 0.5
        }
        traffic.value = traffic.value.copy(rx = smooth[0], tx = smooth[1])
        val peak = smooth.max()
        val div = if (peak >= 900_000) 1e6 else 1e3
        val unit = if (peak >= 900_000) "Мбит/с" else "Кбит/с"
        val f = { v: Double -> String.format(java.util.Locale("ru"), "%.1f", (v / div)).replace('.', ',') }
        val direct = if (hasPhysical) " · напр. ↓" + f(smooth[2]) + " ↑" + f(smooth[3]) else ""
        return " · VPN ↓" + f(smooth[0]) + " ↑" + f(smooth[1]) + direct + " " + unit
    }

    // Keep Binder calls off the UI thread. Cancel the previous sampler on
    // every transition; a slow result cannot update a replacement session.
    private fun startMeter(since: Long) {
        meterJob?.cancel()
        meterJob = meterScope.launch {
            var displayed: String? = null
            while (!stopped && traffic.value.since == since && state.value == TunnelState.UP) {
                val previous = lastCounters
                val generation = networkGeneration
                val baseline = uploadStart
                val (sample, stats) = withContext(Dispatchers.IO) {
                    val counters = counters()
                    val totals = baseline?.let {
                        UploadStats.since(it, meterNative.uploadTotals(), SystemClock.elapsedRealtime())
                    }
                    counters to totals
                }
                if (stopped || traffic.value.since != since || state.value != TunnelState.UP) return@launch
                val now = if (generation == networkGeneration) sample else sample.copy(physical = null)
                if (stats != null && cancel.get()?.isReady(since) == true) upload.value = stats
                if (previous != null && previous === lastCounters) {
                    val text = TunnelState.UP.label + speedText(now, previous)
                    if (text != displayed && refreshNotification(TunnelState.UP, text)) {
                        displayed = text
                    }
                }
                lastCounters = now
                delay(1500)
            }
        }
    }

    private fun openApp() = PendingIntent.getActivity(
        this, 0, Intent(this, MainActivity::class.java),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
    )

    // Initial startForeground remains mandatory. Losing permission to
    // refresh the optional speed text must not interrupt forwarding.
    private fun refreshNotification(status: TunnelState, text: String = status.label): Boolean {
        return try {
            getSystemService(NotificationManager::class.java).notify(NOTIFICATION, notification(status, text))
            true
        } catch (_: SecurityException) {
            // Permission may have changed since startForeground.
            false
        }
    }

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

    private fun update(status: TunnelState, since: Long = 0L, owner: TunnelAttempt? = null) {
        val source = Thread.currentThread()
        main.post {
            if (owner != null && (owner !== cancel.get() || !owner.isReady(since))) return@post
            if (worker === source && !stopped &&
                (state.value != status || status == TunnelState.UP && since != traffic.value.since)) {
                meterJob?.cancel()
                lastCounters = null
                smooth.fill(0.0)
                traffic.value = if (status == TunnelState.UP)
                    TunnelMeter(since) else TunnelMeter()
                state.value = status
                refreshNotification(status)
                if (status == TunnelState.UP) startMeter(since)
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
        val received = SystemClock.elapsedRealtime()
        val requested = intent?.getLongExtra(REQUESTED, received)
            ?.takeIf { it in 0L..received } ?: received
        stopped = false
        timings.value = null
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(CHANNEL, "VPN", NotificationManager.IMPORTANCE_LOW)
        )
        ClientAddress.starting(this)
        state.value = TunnelState.ROUTES
        startForeground(NOTIFICATION, notification(TunnelState.ROUTES))
        meterJob?.cancel()
        uploadStart = null
        upload.value = null
        uploadMarker.value = null
        lastCounters = null
        watchNetworks()
        worker = thread(name = "rdpi-vpn", start = false) {
            try {
                // Android can still be in establish() when the user stops
                // and starts again. Retire that TUN before installing another.
                synchronized(tunnelLock) {
                    if (!stopped && worker === Thread.currentThread()) tunnel(requested)
                }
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

    private fun tunnel(requested: Long) {
        val preparing = SystemClock.elapsedRealtime()
        val vault = Vault(this)
        val profile = requireNotNull(vault.transportProfile())
        val profileAt = SystemClock.elapsedRealtime()
        // The key embeds the UDP inside address (10.77.0.2 per Provisioner);
        // the TCP exit lives one subnet up on rdpi1, and +0x100 carries the
        // address there exactly (10.77.0.2 -> 10.77.1.2). nft forwarding on
        // the server pins both addresses, so a hand-made key that already
        // embeds the TCP address breaks the return path in TCP mode.
        val tcpMode = profile.tcp || profile.mask != null
        if (tcpMode) {
            val baseline = meterNative.uploadTotals()
            val source = Thread.currentThread()
            main.post {
                if (!stopped && worker === source) uploadStart = baseline
            }
        }
        val clientIp = if (tcpMode) profile.clientIp + 0x100 else profile.clientIp
        val clientAddress = if (tcpMode) {
            "${clientIp ushr 24}.${clientIp ushr 16 and 255}.${clientIp ushr 8 and 255}.${clientIp and 255}"
        } else profile.address
        // Tunnel IPv6 mirrors the core derivation fd77:9::<v4 hex> so both
        // tunnel ends and the validator agree without extra configuration.
        val ipv6 = vault.ipv6()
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
        for (pkg in vault.excluded()) {
            try {
                builder.addDisallowedApplication(pkg)
            } catch (_: PackageManager.NameNotFoundException) {
                // Uninstalled since the choice was made.
            }
        }
        val rulesStart = SystemClock.elapsedRealtime()
        val splitText = vault.split()
        val rulesLoaded: Long
        var routeCount = 0
        if (splitText.isNotBlank()) {
            // Route exclusion needs API 33; below that the only honest answer
            // is to refuse rather than silently tunnel what the user asked
            // to keep direct.
            check(Build.VERSION.SDK_INT >= 33) { "Split tunneling needs Android 13 or newer" }
            val split = Split.parse(splitText) { cc -> Split.hasCountry(this, cc) }
            val prefixes = split.exclusions(this)
            rulesLoaded = SystemClock.elapsedRealtime()
            routeCount = prefixes.size
            for (prefix in prefixes) {
                if (stopped || Thread.currentThread() !== worker) return
                builder.excludeRoute(prefix)
            }
        } else rulesLoaded = SystemClock.elapsedRealtime()
        val routesApplied = SystemClock.elapsedRealtime()
        // More-specific DNS routes win even when a DIRECT country includes
        // a configured resolver.
        builder.addRoute("1.1.1.1", 32).addRoute("9.9.9.9", 32)
        // The opening address lookup can overlap local route preparation.
        // Finish it before Android changes the physical default route.
        val waitingAt = SystemClock.elapsedRealtime()
        ClientAddress.beforeTunnel(waitingAt - preparing)
        val current = Thread.currentThread()
        if (stopped || current !== worker) return
        val installing = SystemClock.elapsedRealtime()
        val tun = builder.establish()
        requireNotNull(tun).use { device ->
            val establishedAt = SystemClock.elapsedRealtime()
            val initial = ConnectionTimings(
                workerMs = preparing - requested,
                profileMs = profileAt - preparing,
                builderMs = (rulesStart - profileAt) + (waitingAt - routesApplied),
                loadRulesMs = rulesLoaded - rulesStart,
                applyRulesMs = routesApplied - rulesLoaded,
                excludedRoutes = routeCount,
                addressWaitMs = installing - waitingAt,
                establishMs = establishedAt - installing,
            )
            main.post {
                if (worker === current && !stopped) {
                    timings.value = initial
                    observeDefaultVpn(establishedAt)
                }
            }
            android.util.Log.i("rdpi", "prepare_ms=${installing - preparing} establish_ms=${initial.establishMs} " +
                "worker_ms=${initial.workerMs} profile_ms=${initial.profileMs} builder_ms=${initial.builderMs} " +
                "rules_ms=${initial.loadRulesMs} exclude_ms=${initial.applyRulesMs} " +
                "routes=${initial.excludedRoutes} address_wait_ms=${initial.addressWaitMs}")
            update(TunnelState.DIALING)
            var attempts = 0
            while (!stopped && current === worker) {
                val (reader, writer) = ParcelFileDescriptor.createPipe()
                val attempt = TunnelAttempt { writer.close() }
                try {
                    if (!cancel.compareAndSet(null, attempt) || stopped || current !== worker) return
                    val attemptNumber = ++attempts
                    val dialing = SystemClock.elapsedRealtime()
                    var transportReady: Long? = null
                    val native = NativeClient {
                        val now = SystemClock.elapsedRealtime()
                        attempt.markReady(now)
                        val connected = transportReady ?: dialing
                        main.post {
                            if (worker === current && !stopped) {
                                timings.value = timings.value?.ready(
                                    attemptNumber, now - requested, connected - dialing, now - connected
                                )
                            }
                        }
                        android.util.Log.i("rdpi", "attempt=$attemptNumber ready_ms=${now - dialing} " +
                            "since_request_ms=${now - requested} " +
                            "socket_ms=${connected - dialing} handshake_ms=${now - connected}")
                        update(TunnelState.UP, now, attempt)
                    }
                    val stopFd = reader.fd
                    val result = try {
                        if (tcpMode) {
                            dialTcp(profile, reader).use { transport ->
                                transportReady = SystemClock.elapsedRealtime()
                                native.run(device.fd, transport.fd, stopFd, clientIp, profile.key, 1, profile.mask ?: "")
                            }
                        } else {
                            DatagramSocket(0).use { socket ->
                                check(protect(socket)) { "Cannot protect VPN transport" }
                                socket.connect(InetSocketAddress(profile.entry, profile.port))
                                ParcelFileDescriptor.fromDatagramSocket(socket).use { udp ->
                                    transportReady = SystemClock.elapsedRealtime()
                                    native.run(device.fd, udp.fd, stopFd, clientIp, profile.key, 0, "")
                                }
                            }
                        }
                    } catch (_: SocketTimeoutException) { 1 }
                    catch (_: IOException) { 3 }
                    catch (e: ErrnoException) { if (e.errno == OsConstants.ETIMEDOUT) 1 else 3 }
                    finally { attempt.finishSession() }
                    if (stopped || current !== worker) return
                    check(result >= 0)
                    if (tcpMode) {
                        // Drop has now accounted for packets left in the queue.
                        // Publish the final sample even if the next dial fails.
                        val finalTotals = meterNative.uploadTotals()
                        val sampledAt = SystemClock.elapsedRealtime()
                        main.post {
                            if (worker === current && !stopped) {
                                upload.value = UploadStats.since(uploadStart, finalTotals, sampledAt)
                            }
                        }
                    }
                    val manual = attempt.manualRestart
                    val handover = attempt.networkRestart
                    val stage = when {
                        transportReady == null -> FailureStage.SOCKET
                        attempt.reachedReady -> FailureStage.SESSION
                        else -> FailureStage.HANDSHAKE
                    }
                    val elapsed = SystemClock.elapsedRealtime() - dialing
                    val failure = if (result != 0 && !manual && !handover) {
                        android.util.Log.i("rdpi", "attempt=$attemptNumber end_stage=${stage.code} " +
                            "code=$result attempt_ms=$elapsed")
                        AttemptFailure(attemptNumber, stage, elapsed, result)
                    } else null
                    main.post {
                        if (worker === current && !stopped) {
                            val snapshot = timings.value ?: return@post
                            timings.value = when {
                                manual -> snapshot.copy(manualRestarts = snapshot.manualRestarts + 1)
                                handover -> snapshot.copy(handovers = snapshot.handovers + 1)
                                failure != null -> snapshot.copy(lastFailure = failure)
                                else -> snapshot
                            }
                        }
                    }
                    update(if (manual || handover) TunnelState.DIALING else TunnelState.RETRY)
                    if (failure != null) {
                        attempt.awaitRetry(SystemClock.elapsedRealtime())
                    }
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
                if (e.errno != OsConstants.EINPROGRESS) throw e
            }
            val polls = arrayOf(StructPollfd().apply {
                this.fd = fd
                events = OsConstants.POLLOUT.toShort()
            }, StructPollfd().apply {
                this.fd = stop.fileDescriptor
                events = OsConstants.POLLIN.toShort()
            })
            // A signal can interrupt poll without completing the connection.
            // Retry only that wait, never reset the original connect budget.
            val deadline = SystemClock.elapsedRealtime() + 8_000L
            while (true) {
                val remaining = deadline - SystemClock.elapsedRealtime()
                if (remaining <= 0L) throw SocketTimeoutException("Connection timed out")
                val events = try {
                    Os.poll(polls, remaining.toInt())
                } catch (e: ErrnoException) {
                    if (e.errno == OsConstants.EINTR) continue
                    throw e
                }
                if (events <= 0) throw SocketTimeoutException("Connection timed out")
                if (polls[1].revents.toInt() != 0) throw IOException("Connection cancelled")
                if (polls[0].revents.toInt() != 0) break
            }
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
        meterJob?.cancel()
        meterJob = null
        uploadStart = null
        upload.value = null
        uploadMarker.value = null
        timings.value = null
        traffic.value = TunnelMeter()
        main.removeCallbacks(reconnect)
        stopDefaultObserver()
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
        meterScope.cancel()
        super.onDestroy()
    }
}
