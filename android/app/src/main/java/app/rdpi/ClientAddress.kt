package app.rdpi

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Handler
import android.os.Looper
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.withContext
import java.net.URL
import javax.net.ssl.HttpsURLConnection

/** A public IP is a point-in-time observation of a physical network, not part of a profile. */
internal object ClientAddress {
    val value = MutableStateFlow("")
    private var unregister: (() -> Unit)? = null

    fun clear() {
        value.value = ""
        unregister?.invoke()
        unregister = null
    }

    private fun physical(cm: ConnectivityManager, network: Network): Boolean {
        val caps = cm.getNetworkCapabilities(network) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
            caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN) &&
            caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
    }

    @Suppress("DEPRECATION")
    fun observe(context: Context, ip: String) {
        clear()
        if (ip.isBlank()) return
        val cm = context.applicationContext.getSystemService(ConnectivityManager::class.java)
        val paths = cm.allNetworks.filter { physical(cm, it) }.toSet()
        val callback = object : ConnectivityManager.NetworkCallback() {
            override fun onLost(network: Network) {
                if (network in paths) clear()
            }
            override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
                if (network !in paths && caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)) clear()
            }
        }
        val request = NetworkRequest.Builder()
            .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
            .addCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN).build()
        runCatching {
            cm.registerNetworkCallback(request, callback, Handler(Looper.getMainLooper()))
            unregister = { runCatching { cm.unregisterNetworkCallback(callback) }; Unit }
            value.value = ip
        }
    }

    /** Explicit foreground request only. Never protect a socket, bind to a bypass or change VPN routes. */
    suspend fun measure(context: Context): String = withContext(Dispatchers.IO) {
        val cm = context.getSystemService(ConnectivityManager::class.java)
        val net = requireNotNull(cm.activeNetwork)
        check(!TunnelService.state.value.active && physical(cm, net))
        val conn = URL("https://api.ipify.org/").openConnection() as HttpsURLConnection
        try {
            conn.instanceFollowRedirects = false
            conn.connectTimeout = 4000
            conn.readTimeout = 4000
            conn.useCaches = false
            check(conn.responseCode == 200)
            val ip = conn.inputStream.bufferedReader(Charsets.US_ASCII).use {
                val buf = CharArray(32)
                val count = it.readBlock(buf)
                require(count in 7..17)
                String(buf, 0, count).trim()
            }
            validateServer(ip)
            check(!TunnelService.state.value.active && net == cm.activeNetwork && physical(cm, net))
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
