package app.rdpi

import java.io.DataInputStream
import java.io.InputStream
import java.nio.ByteBuffer
import java.util.Locale
import java.util.zip.InflaterInputStream
import kotlin.math.*

/** Encrypted visual metadata. Never serialized into a link or passed to the tunnel. */
data class OrbitHints(val exit: String = "", val relayPin: String = "", val exitPin: String = "") {
    fun encode() = listOf(exit, relayPin, exitPin).joinToString("\n").encodeToByteArray()

    companion object {
        fun decode(bytes: ByteArray): OrbitHints {
            val (exit, relayPin, exitPin) = bytes.decodeToString().split('\n')
            return OrbitHints(exit, relayPin, exitPin)
        }
    }
}

internal data class Place(val country: String, val lat: Double, val lon: Double) {
    val name: String get() = Locale("", country).getDisplayCountry(Locale("ru"))
    val flag: String get() = country.map { Character.toChars(0x1f1e6 + (it - 'A')).concatToString() }.joinToString("")
    fun label() = String.format(Locale.ROOT, "%s %.2f %.2f", country, lat, lon)
    fun vector(): Vec {
        val a = Math.toRadians(lat)
        val b = Math.toRadians(lon)
        return Vec(cos(a) * sin(b), sin(a), cos(a) * cos(b))
    }

    companion object {
        fun parse(input: String): Place? {
            val parts = input.trim().split(Regex("\\s+"))
            if (parts.size != 3) return null
            val code = parts[0].uppercase(Locale.ROOT)
            val lat = parts[1].replace(',', '.').toDoubleOrNull() ?: return null
            val lon = parts[2].replace(',', '.').toDoubleOrNull() ?: return null
            if (code !in Locale.getISOCountries() || lat !in -90.0..90.0 || lon !in -180.0..180.0) return null
            return Place(code, lat, lon)
        }
    }
}

internal data class Vec(val x: Double, val y: Double, val z: Double)
internal data class Route(val relay: Place? = null, val exit: Place? = null, val client: Place? = null) {
    val stops get() = listOf(client, relay, exit)
    val legs get() = stops.zipWithNext().mapNotNull { (a, b) ->
        if (a == null || b == null || a == b) null else a to b
    }
    val centre: Place get() {
        val places = stops.filterNotNull().distinct()
        val a = places.firstOrNull() ?: return Place("", 35.0, 30.0)
        if (places.size == 1) return a
        val vectors = places.map { it.vector() }
        val x = vectors.sumOf { it.x }
        val z = vectors.sumOf { it.z }
        val y = vectors.sumOf { it.y }
        if (hypot(hypot(x, z), y) < 1e-8) return a
        return Place("", Math.toDegrees(atan2(y, hypot(x, z))), Math.toDegrees(atan2(x, z)))
    }
}

/** The map and both endpoints use the very same orthographic transform. */
internal class Projection(lat: Double, lon: Double) {
    private val sa = sin(Math.toRadians(lat))
    private val ca = cos(Math.toRadians(lat))
    private val sb = sin(Math.toRadians(lon))
    private val cb = cos(Math.toRadians(lon))

    private inline fun <T> transform(v: Vec, use: (Double, Double, Double) -> T): T {
        val f = v.x * sb + v.z * cb
        return use(v.x * cb - v.z * sb, f * sa - v.y * ca, f * ca + v.y * sa)
    }

    fun project(v: Vec) = transform(v, ::Vec)
    inline fun visible(v: Vec, draw: (Double, Double, Double) -> Unit) =
        transform(v) { x, y, z -> if (z > 0) draw(x, y, z) }
}

/** Fixed-width big-endian records, sorted by unsigned IPv4 range start. */
internal class OrbitDb(index: ByteArray, private val open: () -> InputStream) {
    private val blocks = ByteBuffer.wrap(index)
    private fun find(data: ByteBuffer, stride: Int, address: Long): Int {
        var lo = 0
        var hi = data.limit() / stride
        while (lo < hi) {
            val mid = (lo + hi) ushr 1
            if ((data.getInt(mid * stride).toLong() and 0xffffffffL) <= address) lo = mid + 1
            else hi = mid
        }
        require(lo > 0)
        return (lo - 1) * stride
    }

    fun lookup(ip: String, pin: String = ""): Place? {
        Place.parse(pin)?.let { return it }
        if (ip.isBlank()) return null
        val address = ipv4(ip).toLong() and 0xffffffffL
        val pos = find(blocks, 8, address)
        val offset = blocks.getInt(pos + 4)
        val bytes = open().use { src ->
            DataInputStream(src).apply { require(skipBytes(offset) == offset) }
            InflaterInputStream(src).use { it.readBytes() }
        }
        require(bytes.size in 10..10240 && bytes.size % 10 == 0)
        val data = ByteBuffer.wrap(bytes)
        val i = find(data, 10, address)
        val code = bytes.decodeToString(i + 4, i + 6)
        if (code == "ZZ" || code == "XX") return null
        val lat = data.getShort(i + 6) / 100.0
        val lon = data.getShort(i + 8) / 100.0
        if (lat == 0.0 && lon == 0.0) return null
        return Place(code, lat, lon)
    }
}

/** Screen-space dimensions. The midpoint of a quadratic is lifted by half this amount. */
internal fun controlLift(span: Float, radius: Float): Float {
    if (radius <= 0f || span <= .22f * radius) return 0f
    val t = ((span / radius - .22f) / .55f).coerceIn(0f, 1f)
    return min(.40f * span, .52f * radius) * t * t * (3f - 2f * t)
}

internal fun pinRadius(nearest: Float, maxSize: Float): Float =
    min(maxSize, nearest * .175f).coerceAtLeast(maxSize * .28f)
