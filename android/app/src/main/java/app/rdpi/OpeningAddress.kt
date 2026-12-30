package app.rdpi

import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

/** An opening owns one sample. A service restart only joins that sample. */
internal class OpeningAddress {
    private val current = MutableStateFlow("")
    val value = current.asStateFlow()
    private var opened = false
    private var pending: CountDownLatch? = null
    private var requestedNanos = 0L

    @Synchronized
    fun open(): CountDownLatch {
        opened = true
        pending?.countDown()
        requestedNanos = System.nanoTime()
        return CountDownLatch(1).also { pending = it }
    }

    @Synchronized
    fun firstTileStart(): CountDownLatch? = if (opened) null else open()

    @Synchronized
    fun owns(request: CountDownLatch) = request === pending

    @Synchronized
    fun complete(request: CountDownLatch, address: String?) {
        if (!owns(request)) return
        if (!address.isNullOrBlank()) current.value = address
        pending = null
        request.countDown()
    }

    @Synchronized
    fun manual(address: String) {
        opened = true
        current.value = address
        pending?.countDown()
        pending = null
    }

    /** Called on the VPN worker, never the main thread. Discard late results. */
    fun beforeTunnel(timeoutMs: Long = 1500) {
        val (request, age) = synchronized(this) {
            val active = pending ?: return
            active to (System.nanoTime() - requestedNanos).coerceAtLeast(0L)
        }
        try {
            // Opening the app may have started the lookup well before the tap.
            // Do not restart the same 1.5 s allowance when the service starts.
            val remaining = TimeUnit.MILLISECONDS.toNanos(1500L) - age
            val wait = minOf(remaining, TimeUnit.MILLISECONDS.toNanos(timeoutMs))
            if (wait > 0) request.await(wait, TimeUnit.NANOSECONDS)
        } finally {
            complete(request, null)
        }
    }
}
