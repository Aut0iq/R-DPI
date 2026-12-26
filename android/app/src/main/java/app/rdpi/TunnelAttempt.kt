package app.rdpi

import java.io.Closeable
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

// Each attempt owns one writer. A delayed handover can only close the
// writer captured at the network event, even if a new attempt has started.
internal class TunnelAttempt(private val closeWriter: () -> Unit) : Closeable {
    private val cancelled = CountDownLatch(1)

    // READY and the return from native.run happen on the same worker.
    @Volatile private var readyAt: Long? = null
    @Volatile var manualRestart = false
        private set

    @Synchronized fun restartIfReady(since: Long): Boolean {
        if (since != readyAt || cancelled.count == 0L) return false
        manualRestart = true
        close()
        return true
    }
    @Volatile private var waiting = false

    fun markReady(elapsedMs: Long) {
        readyAt = elapsedMs
    }

    fun retryDelayMs(elapsedMs: Long): Long {
        val since = readyAt ?: return 1800
        // A new attempt starts with no credit for a previous stable session.
        return if (elapsedMs - since >= 10_000) 250 else 1800
    }

    fun awaitRetry(elapsedMs: Long): Boolean {
        waiting = true
        return try {
            cancelled.await(retryDelayMs(elapsedMs), TimeUnit.MILLISECONDS)
        } finally {
            waiting = false
        }
    }

    fun wakeIfWaiting(): Boolean {
        if (!waiting) return false
        close()
        return true
    }

    @Synchronized override fun close() {
        if (cancelled.count == 0L) return
        try {
            closeWriter()
        } finally {
            cancelled.countDown()
        }
    }
}

// Main handler only. Each 600 ms window belongs to one attempt. Compare
// the resulting set to its initial snapshot instead of counting callbacks.
internal class ValidatedPaths<T> {
    private val paths = mutableSetOf<T>()
    private var initialized = false
    private var pending: TunnelAttempt? = null
    private var initial = emptySet<T>()
    private var lostOriginal = false

    // True requests a new timer. Duplicate updates never extend a window.
    fun update(path: T, validated: Boolean, attempt: TunnelAttempt?, lost: Boolean = false): Boolean {
        if (lost && pending === attempt && path in initial) lostOriginal = true
        if ((path in paths) == validated) return false
        val start = initialized && attempt != null && pending !== attempt
        val before = if (start) paths.toSet() else emptySet()
        if (validated) paths.add(path) else paths.remove(path)
        initialized = true
        if (validated && attempt?.wakeIfWaiting() == true) return false
        if (!start) return false
        pending = attempt
        initial = before
        lostOriginal = lost
        return true
    }

    fun finish(current: TunnelAttempt?) {
        val previous = pending
        pending = null
        val changed = lostOriginal || paths != initial
        initial = emptySet()
        lostOriginal = false
        if (previous != null && previous === current && changed) previous.close()
    }
}
