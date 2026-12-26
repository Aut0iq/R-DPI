package app.rdpi

import kotlin.concurrent.thread
import org.junit.Assert.*
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

class TunnelAttemptTest {
    @Test fun reconnectOnlyClosesTheMatchingReadyAttemptOnce() {
        var closed = 0
        val attempt = TunnelAttempt { closed++ }
        assertFalse(attempt.restartIfReady(123L))
        attempt.markReady(123L)
        assertFalse(attempt.restartIfReady(122L))
        assertTrue(attempt.restartIfReady(123L))
        assertFalse(attempt.restartIfReady(123L))
        assertTrue(attempt.manualRestart)
        assertEquals(1, closed)
        assertTrue(attempt.awaitRetry(124L))
        val next = TunnelAttempt { closed++ }
        next.markReady(125L)
        assertFalse(next.restartIfReady(123L))
        assertFalse(next.manualRestart)
        assertEquals(1, closed)
    }

    @Test fun briefValidationFlapLeavesWorkingSessionAlone() {
        val paths = ValidatedPaths<Int>()
        var closed = 0
        val attempt = TunnelAttempt { closed++ }
        assertFalse(paths.update(1, false, attempt))
        assertFalse(paths.update(1, true, attempt))
        assertFalse(paths.update(1, true, attempt))
        assertTrue(paths.update(1, false, attempt))
        assertFalse(paths.update(1, false, attempt))
        assertFalse(paths.update(1, true, attempt))
        paths.finish(attempt)
        assertEquals(0, closed)
        attempt.close()
    }

    @Test fun transientSecondNetworkDoesNotInterruptTheOriginal() {
        val paths = ValidatedPaths<Int>()
        var closed = 0
        val attempt = TunnelAttempt { closed++ }
        paths.update(1, true, attempt)
        assertTrue(paths.update(2, true, attempt))
        assertFalse(paths.update(2, false, attempt, lost = true))
        paths.finish(attempt)
        assertEquals(0, closed)
        attempt.close()
    }

    @Test fun physicalLossRequiresAFreshSessionEvenIfIdIsReused() {
        val paths = ValidatedPaths<Int>()
        var closed = 0
        val attempt = TunnelAttempt { closed++ }
        paths.update(1, true, attempt)
        assertTrue(paths.update(1, false, attempt))
        assertFalse(paths.update(1, false, attempt, lost = true))
        assertFalse(paths.update(1, true, attempt))
        paths.finish(attempt)
        assertEquals(1, closed)
    }

    @Test fun switchToAnotherNetworkUsesOneTimerAndOneClose() {
        val paths = ValidatedPaths<Int>()
        var closed = 0
        val attempt = TunnelAttempt { closed++ }
        paths.update(1, true, attempt)
        assertTrue(paths.update(2, true, attempt))
        assertFalse(paths.update(1, false, attempt, lost = true))
        assertFalse(paths.update(2, true, attempt))
        paths.finish(attempt)
        paths.finish(attempt)
        assertEquals(1, closed)
    }

    @Test fun sustainedValidationLossAndReturnBothTriggerRecovery() {
        val paths = ValidatedPaths<Int>()
        var closed = 0
        val first = TunnelAttempt { closed++ }
        paths.update(1, true, first)
        assertTrue(paths.update(1, false, first))
        paths.finish(first)
        assertEquals(1, closed)
        val second = TunnelAttempt { closed++ }
        assertTrue(paths.update(1, true, second))
        paths.finish(second)
        assertEquals(2, closed)
    }

    @Test fun onlyAStableReadySessionGetsOneFastRetry() {
        val first = TunnelAttempt {}
        assertEquals(1800L, first.retryDelayMs(99_000))
        first.markReady(100_000)
        assertEquals(1800L, first.retryDelayMs(109_999))
        assertEquals(250L, first.retryDelayMs(110_000))
        assertEquals(1800L, TunnelAttempt {}.retryDelayMs(120_000))
    }

    @Test fun firstValidatedNetworkWakesAnOfflineRetry() {
        val attempt = TunnelAttempt {}
        val paths = ValidatedPaths<Int>()
        val woke = CountDownLatch(1)
        val worker = thread {
            if (attempt.awaitRetry(0)) woke.countDown()
        }
        try {
            val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(1)
            while (worker.state != Thread.State.TIMED_WAITING && System.nanoTime() < deadline) {
                Thread.sleep(1)
            }
            assertFalse(paths.update(1, true, attempt))
            assertTrue(woke.await(1, TimeUnit.SECONDS))
        } finally {
            attempt.close()
            worker.join()
        }
    }

    @Test fun lateCancellationCannotCloseANewAttempt() {
        var closed = 0
        val first = TunnelAttempt { closed++ }
        val next = TunnelAttempt { closed++ }
        val paths = ValidatedPaths<Int>()
        paths.update(1, true, first)
        assertTrue(paths.update(1, false, first))
        first.close()
        paths.finish(next)
        assertTrue(first.awaitRetry(0))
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
            if (attempt.awaitRetry(0)) woke.countDown()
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
        TunnelAttempt {}.use { assertFalse(it.awaitRetry(0)) }
    }
}
