package app.rdpi

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.net.URL
import java.util.concurrent.CountDownLatch
import javax.net.ssl.HttpsURLConnection
import kotlin.concurrent.thread

/** Shared by the UI and quick settings. The public IP stays in this process only. */
internal object ClientAddress {
    private val session = OpeningAddress()
    val value = session.value

    fun opened(context: Context) {
        // An open during DIALING must not retire the tile's still-pending preflight.
        if (!TunnelService.state.value.active) sample(context.applicationContext, session.open())
    }

    fun starting(context: Context) {
        // A cold tile launch has no preceding Activity. A later tile tap is a reconnect.
        session.firstTileStart()?.let { sample(context.applicationContext, it) }
    }

    fun beforeTunnel(preparedMs: Long) = session.beforeTunnel((1500L - preparedMs).coerceAtLeast(0L))
    fun remember(ip: String) = session.manual(ip)

    private fun sample(context: Context, request: CountDownLatch) {
        thread(name = "orbit-location", isDaemon = true) {
            val ip = runCatching { fetch(context) { session.owns(request) } }.getOrNull()
            session.complete(request, ip)
        }
    }

    private fun physical(cm: ConnectivityManager, network: Network): Boolean {
        val caps = cm.getNetworkCapabilities(network) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
            caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN) &&
            caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
    }

    suspend fun measure(context: Context): String = withContext(Dispatchers.IO) {
        fetch(context) { !TunnelService.state.value.active }
    }

    // Only the default physical route. No bypass sockets and no requests through the exit.
    private fun fetch(context: Context, allowed: () -> Boolean): String {
        val cm = context.getSystemService(ConnectivityManager::class.java)
        val net = requireNotNull(cm.activeNetwork)
        check(allowed() && physical(cm, net))
        val conn = URL("https://api.ipify.org/").openConnection() as HttpsURLConnection
        return try {
            conn.instanceFollowRedirects = false
            conn.connectTimeout = 2500
            conn.readTimeout = 2500
            conn.useCaches = false
            check(conn.responseCode == 200)
            val ip = conn.inputStream.bufferedReader(Charsets.US_ASCII).use {
                val buf = CharArray(32)
                val count = it.readBlock(buf)
                require(count in 7..17)
                String(buf, 0, count).trim()
            }
            validateServer(ip)
            check(allowed() && net == cm.activeNetwork && physical(cm, net))
            ip
        } finally {
            conn.disconnect()
        }
    }

    private fun java.io.Reader.readBlock(buf: CharArray): Int {
        var count = 0
        while (count < buf.size) {
            val read = read(buf, count, buf.size - count)
            if (read < 0) break
            count += read
        }
        return count
    }
}
