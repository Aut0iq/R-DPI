package app.rdpi

import java.io.Closeable
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

// Each attempt owns one writer. A delayed handover can only close the
// writer captured at the network event, even if a new attempt has started.
internal class TunnelAttempt(private val closeWriter: () -> Unit) : Closeable {
    private val cancelled = CountDownLatch(1)

    fun awaitRetry() = cancelled.await(1800, TimeUnit.MILLISECONDS)

    @Synchronized override fun close() {
        if (cancelled.count == 0L) return
        try {
            closeWriter()
        } finally {
            cancelled.countDown()
        }
    }
}

// Accessed only from the main handler. The first valid path is the initial
// snapshot. Revalidation can occur without an intervening onLost callback.
internal class ValidatedPaths<T> {
    private val paths = mutableSetOf<T>()
    private var initialized = false

    fun update(path: T, validated: Boolean): Boolean {
        if (!validated) return paths.remove(path)
        if (!paths.add(path)) return false
        val changed = initialized
        initialized = true
        return changed
    }
}
