package app.rdpi

import kotlin.concurrent.thread
import org.junit.Assert.*
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

class TunnelAttemptTest {
    @Test fun revalidationAndLossAreReportedOnce() {
        val paths = ValidatedPaths<Int>()
        assertFalse(paths.update(1, false))
        assertFalse(paths.update(1, true))
        assertFalse(paths.update(1, true))
        assertTrue(paths.update(1, false))
        assertFalse(paths.update(1, false))
        assertTrue(paths.update(1, true))
        assertTrue(paths.update(2, true))
        assertTrue(paths.update(1, false))
        assertFalse(paths.update(2, true))
    }

    @Test fun lateCancellationCannotCloseANewAttempt() {
        var closed = 0
        val first = TunnelAttempt { closed++ }
        val next = TunnelAttempt { closed++ }
        first.close()
        first.close()
        assertTrue(first.awaitRetry())
        assertEquals(1, closed)
        next.close()
        assertEquals(2, closed)
    }

    @Test fun cancellationWakesRetry() {
        val attempt = TunnelAttempt {}
        val waiting = CountDownLatch(1)
        val woke = CountDownLatch(1)
        val worker = thread {
            waiting.countDown()
            if (attempt.awaitRetry()) woke.countDown()
        }
        try {
            assertTrue(waiting.await(2, TimeUnit.SECONDS))
            attempt.close()
            assertTrue(woke.await(1, TimeUnit.SECONDS))
        } finally {
            attempt.close()
            worker.join()
        }
    }

    @Test fun ordinaryFailureKeepsTheRetryDelay() {
        TunnelAttempt {}.use { assertFalse(it.awaitRetry()) }
    }
}
