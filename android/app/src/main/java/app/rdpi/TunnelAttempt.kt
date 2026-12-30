package app.rdpi

import java.io.Closeable
import java.io.IOException
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

// Each attempt owns one writer. A delayed handover can only close the
// writer captured at the network event, even if a new attempt has started.
internal class TunnelAttempt(private val closeWriter: () -> Unit) : Closeable {
    private val cancelled = CountDownLatch(1)

    // READY and the return from native.run happen on the same worker.
    @Volatile private var readyAt: Long? = null
    @Volatile private var finished = false
    val reachedReady: Boolean get() = readyAt != null
    @Volatile var networkRestart = false
        private set
    @Volatile var manualRestart = false
        private set

    fun isReady(since: Long): Boolean = since == readyAt && !finished && cancelled.count != 0L

    // Keep cancellation available to wake a retry, but retire ownership of
    // READY as soon as the native session returns, before sleeping for retry.
    @Synchronized fun finishSession() {
        finished = true
    }

    @Synchronized fun restartIfReady(since: Long): Boolean {
        if (!isReady(since)) return false
        manualRestart = true
        close()
        return true
    }

    @Synchronized fun restartForNetwork() {
        if (cancelled.count == 0L) return
        // After native return this only wakes the retry delay. Preserve
        // the reason the session actually ended.
        if (!finished) networkRestart = true
        close()
    }

    fun markReady(elapsedMs: Long) {
        readyAt = elapsedMs
    }

    fun retryDelayMs(elapsedMs: Long): Long {
        val since = readyAt ?: return 1800
        // A new attempt starts with no credit for a previous stable session.
        return if (elapsedMs - since >= 10_000) 250 else 1800
    }

    fun awaitRetry(elapsedMs: Long): Boolean {
        finishSession()
        return cancelled.await(retryDelayMs(elapsedMs), TimeUnit.MILLISECONDS)
    }

    fun wakeIfWaiting(): Boolean {
        // A newly validated path may arrive between the native return and
        // awaitRetry(). Latch it now so that no wakeup is lost in that gap.
        if (!finished || cancelled.count == 0L) return false
        close()
        return true
    }

    @Synchronized override fun close() {
        if (cancelled.count == 0L) return
        try {
            closeWriter()
        } catch (_: IOException) {
            // A pipe already being torn down must not abort service teardown.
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
        if (previous != null && previous === current && changed) previous.restartForNetwork()
    }
}
