package app.rdpi

import org.junit.Assert.*
import org.junit.Test
import kotlin.concurrent.thread

class OpeningAddressTest {
    @Test fun reconnectAndQuickTileUseTheSameOpening() {
        val map = OpeningAddress()
        val first = map.open()
        map.complete(first, "192.0.2.1")
        repeat(5) {
            assertNull(map.firstTileStart())
            map.beforeTunnel(0)
            assertEquals("192.0.2.1", map.value.value)
        }
        val next = map.open()
        assertEquals("192.0.2.1", map.value.value)
        map.complete(next, "192.0.2.2")
        assertEquals("192.0.2.2", map.value.value)
    }

    @Test fun coldTileJoinsOneRequestBeforeStarting() {
        val map = OpeningAddress()
        val request = requireNotNull(map.firstTileStart())
        assertNull(map.firstTileStart())
        val result = thread { map.complete(request, "192.0.2.3") }
        map.beforeTunnel()
        result.join()
        assertEquals("192.0.2.3", map.value.value)
    }

    @Test fun failureOrTimeoutKeepsPreviousPointAndRejectsLateExit() {
        val map = OpeningAddress()
        map.manual("192.0.2.1")
        map.complete(map.open(), null)
        val delayed = map.open()
        map.beforeTunnel(0)
        map.complete(delayed, "203.0.113.1")
        assertEquals("192.0.2.1", map.value.value)
        assertNull(map.firstTileStart())
    }

    @Test fun oldResultsCannotOverrideNewerOpeningOrManualAddress() {
        val map = OpeningAddress()
        val first = map.open()
        val second = map.open()
        map.complete(first, "192.0.2.1")
        assertTrue(map.owns(second))
        assertEquals("", map.value.value)
        map.manual("192.0.2.2")
        map.complete(second, "192.0.2.3")
        assertEquals("192.0.2.2", map.value.value)
    }
}
