package app.rdpi

import org.junit.Assert.*
import org.junit.Test
import java.io.File

class OrbitTest {
    @Test fun lookupUsesUnsignedRangesAndProviderCorrections() {
        val root = File("src/main/assets/orbit")
        val db = OrbitDb(File(root, "cities.idx").readBytes()) { File(root, "cities.orbit").inputStream() }
        assertNull(db.lookup("10.0.0.1"))
        assertNull(db.lookup(""))
        assertNull(db.lookup("255.255.255.255"))
        assertEquals("FI", db.lookup("2.26.142.0")?.country)
        assertEquals("FI", db.lookup("2.26.142.255")?.country)
        assertEquals("RU", db.lookup("185.28.173.1")?.country)
        assertEquals("FI", db.lookup("10.0.0.1", "FI 60.17 24.94")?.country)
    }

    @Test fun mapHintsStayOutOfLinks() {
        val profile = Profile("203.0.113.8", 41001, "10.77.0.2", DeploymentKeys().role('c'))
        val hints = OrbitHints("192.0.2.2", "FI 60.17 24.94")
        assertEquals(hints, OrbitHints.decode(hints.encode()))
        assertEquals(profile.link(), profile.mapped(hints).link())
        assertEquals(hints, profile.mapped(hints).transport(true).orbit)
        assertEquals(OrbitHints(), Profile.parse(profile.mapped(hints).link()).orbit)
        assertNull(Place.parse("FI 91 40"))
        assertNull(Place.parse("RU NaN 40"))
        assertNull(Place.parse("XX 0 0"))
    }

    @Test fun arcsConnectOnlyAdjacentVisibleRoles() {
        val c = Place("RU", 43.1, 131.9)
        val r = Place("RU", 55.75, 37.62)
        val x = Place("FI", 60.17, 24.94)
        val route = Route(r, x, c)
        assertEquals(listOf(c to r, r to x), route.legs)
        assertTrue(Route(null, x, c).legs.isEmpty())
        assertEquals(listOf(c to r), Route(r, r, c).legs)
        for (angle in -28..28) {
            val camera = Projection(route.centre.lat, route.centre.lon + angle)
            assertTrue(route.stops.all { camera.project(it!!.vector()).z > 0 })
        }
    }

    @Test fun nearbyServersKeepAVisibleStraightSegmentDuringRotation() {
        val r = Place("RU", 55.75, 37.62)
        val x = Place("FI", 60.17, 24.94)
        val route = Route(r, x, Place("RU", 43.1, 131.9))
        val radius = 307f
        for (angle in -28..28) {
            val camera = Projection(route.centre.lat, route.centre.lon + angle)
            val a = camera.project(r.vector())
            val b = camera.project(x.vector())
            val span = kotlin.math.hypot(a.x - b.x, a.y - b.y).toFloat() * radius
            assertEquals(0f, controlLift(span, radius), 0f)
            assertTrue(pinRadius(span, 16f) * 4f < span)
        }
    }

    @Test fun longArcIsSmoothAndBounded() {
        assertEquals(0f, controlLift(0f, 100f), 0f)
        assertTrue(controlLift(100f, 100f) > 0f)
        for (length in 1..200) {
            val lift = controlLift(length.toFloat(), 100f)
            assertTrue(lift >= 0f && lift <= 52.001f && lift <= length * .401f)
        }
        assertEquals(16f, pinRadius(Float.POSITIVE_INFINITY, 16f), 0f)
    }

    @Test fun rotationAndDateline() {
        val eu = Place("FI", 60.17, 24.94)
        val v = Projection(eu.lat, eu.lon).project(eu.vector())
        assertEquals(1.0, v.z, 1e-6)
        assertEquals(0.0, v.x, 1e-6)
        assertEquals(0.0, v.y, 1e-6)
        val edge = Route(Place("US", 10.0, 179.0), Place("US", 10.0, -179.0))
        assertEquals(180.0, kotlin.math.abs(edge.centre.lon), 1e-6)
        val camera = Projection(0.0, 0.0)
        assertTrue(camera.project(edge.relay!!.vector()).z < 0)
        assertEquals(1.0, camera.project(Place("US", 0.0, 90.0).vector()).x, 1e-6)
        var hidden = true
        camera.visible(edge.exit!!.vector()) { _, _, _ -> hidden = false }
        assertTrue(hidden)
    }
}
