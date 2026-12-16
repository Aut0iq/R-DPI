package app.rdpi

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.net.VpnService
import android.os.Handler
import android.os.Looper
import android.content.pm.PackageManager
import android.os.ParcelFileDescriptor
import java.io.IOException
import java.net.DatagramSocket
import java.net.InetSocketAddress
import kotlin.concurrent.thread
import kotlinx.coroutines.flow.MutableStateFlow

class NativeClient(private val ready: () -> Unit) {
    companion object { init { System.loadLibrary("rdpi_jni") } }
    fun onReady() = ready()
    external fun run(tun: Int, udp: Int, cancel: Int, clientIp: Int, key: ByteArray): Int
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

    private fun openApp() = PendingIntent.getActivity(
        this, 0, Intent(this, MainActivity::class.java),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
    )

    private fun notification(status: TunnelState): Notification {
        val stop = PendingIntent.getService(
            this, 1, Intent(this, TunnelService::class.java).setAction(STOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        return Notification.Builder(this, CHANNEL)
            .setContentTitle("R-DPI").setContentText(status.label)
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
        val builder = Builder().setSession("R-DPI").setMtu(1280)
            .addAddress(profile.address, 32)
            .addRoute("0.0.0.0", 0)
            .addDnsServer("1.1.1.1").addDnsServer("9.9.9.9")
            .setBlocking(false).setConfigureIntent(openApp())
        for (pkg in Vault(this).excluded()) {
            try {
                builder.addDisallowedApplication(pkg)
            } catch (_: PackageManager.NameNotFoundException) {
                // Uninstalled since the choice was made.
            }
        }
        val tun = builder.establish()
        requireNotNull(tun).use { device ->
            while (!stopped) {
                val result = try {
                    DatagramSocket(0).use { socket ->
                        check(protect(socket)) { "Cannot protect VPN transport" }
                        socket.connect(InetSocketAddress(profile.entry, profile.port))
                        ParcelFileDescriptor.fromDatagramSocket(socket).use { udp ->
                            native.run(device.fd, udp.fd, stopFd, profile.clientIp, profile.key)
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
