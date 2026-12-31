package app.rdpi

import org.junit.Assert.*
import org.junit.Test

class ConnectionStatsTest {
    @Test fun liveGaugeMayDecreaseWhileTotalsAdvance() {
        val start = longArrayOf(1, 2, 2000, 0, 50, 0, 1, 100, 100, 4)
        val end = longArrayOf(1, 4, 5000, 1, 70, 0, 2, 130, 0, 7)
        val sample = requireNotNull(UploadStats.since(start, end, 1L))
        assertEquals(1.5, sample.averageWaitMs!!, 0.0)
        assertEquals(30L, sample.fullUs)
        assertEquals(1L, sample.tcpSamples)
        assertEquals(0L, sample.currentFullUs)
        assertEquals(3L, sample.dropped)
        assertNull(UploadStats.since(end, start, 2L))
        assertNull(UploadStats.since(start, LongArray(6), 2L))
    }

    @Test fun dropsAreCountedSinceMarkerAndCannotGoBackwards() {
        val baseline = LongArray(10)
        val start = baseline.copyOf().apply { this[9] = 8 }
        val marker = requireNotNull(UploadStats.since(baseline, start, 10))
        val current = marker.copy(dropped = 12, sampledAtMs = 20)
        assertEquals(4L, requireNotNull(current.after(marker)).dropped)
        assertNull(current.copy(dropped = 7).after(marker))
        assertNull(UploadStats.since(start, baseline, 20))
        assertNull(UploadStats.since(LongArray(9), LongArray(9), 20))
    }

    @Test fun markerDuringFullQueueCountsOnlyTheRemainingInterval() {
        val a = UploadStats(1, 0, 0, 0, 0, 0, 0, 5000, 5000, 0, 10)
        val b = a.copy(fullUs = 8000, currentFullUs = 8000, sampledAtMs = 13)
        val interval = requireNotNull(b.after(a))
        assertEquals(0L, interval.full)
        assertEquals(3000L, interval.currentFullUs)
        assertNull(interval.averageWaitMs)
        assertNull(a.after(b))
    }

    @Test fun lateReadyCannotRestartAnEndedSession() {
        var closed = 0
        val attempt = TunnelAttempt { closed++ }
        attempt.markReady(10)
        attempt.finishSession()
        assertFalse(attempt.restartIfReady(10))
        assertTrue(attempt.wakeIfWaiting())
        assertTrue(attempt.awaitRetry(11))
        assertFalse(attempt.networkRestart)
        assertEquals(1, closed)
    }

    @Test fun firstReadySurvivesHandover() {
        val start = ConnectionTimings(1, 2, 3, 4, 5, 6, 7, 8)
        val next = start.ready(2, 2200, 100, 200).ready(3, 12000, 50, 100)
        assertEquals(2200L, next.firstReadyMs)
        assertEquals(2, next.firstReadyAttempt)
        assertEquals(3, next.latestReadyAttempt)
        assertEquals(50L, next.socketMs)
    }
}
