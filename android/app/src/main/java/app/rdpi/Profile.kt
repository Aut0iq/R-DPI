package app.rdpi

import java.security.SecureRandom
import java.util.Base64

private val addressPart = Regex("0|[1-9][0-9]{0,2}")

fun ipv4(text: String): Int {
    val parts = text.split('.')
    require(parts.size == 4)
    return parts.fold(0) { acc, part ->
        require(addressPart.matches(part) && part.toInt() <= 255)
        (acc shl 8) or part.toInt()
    }
}

fun validateServer(text: String) {
    val value = ipv4(text)
    val first = value ushr 24
    require(first in 1..223 && first != 127 && value ushr 16 != 0xa9fe)
}

class Profile(
    val entry: String, val port: Int, val address: String, val key: ByteArray,
    val tcp: Boolean = false, val mask: String? = null, val orbit: OrbitHints = OrbitHints()
) {
    val clientIp = ipv4(address)

    init {
        validateServer(entry)
        require(port in 1..65535)
        require(clientIp ushr 24 == 10 || clientIp ushr 20 == 0xac1 || clientIp ushr 16 == 0xc0a8)
        require(key.size == 81 && key[0] == 'c'.code.toByte())
        require((17..48).any { key[it] != key[it + 32] })
        require((17..48).any { key[it] != 0.toByte() } && (49..80).any { key[it] != 0.toByte() })
    }

    fun transport(value: Boolean) = Profile(entry, port, address, key, value, mask, orbit)

    fun mapped(hints: OrbitHints) = Profile(entry, port, address, key, tcp, mask, hints)

    fun link(): String {
        val data = Base64.getUrlEncoder().withoutPadding().encodeToString(key)
        if (mask != null) {
            return "rdpi://v3/tls/$entry/$port/$address/$mask/$data"
        }
        val mode = if (tcp) "tcp" else "udp"
        return "rdpi://v2/$mode/$entry/$port/$address/$data"
    }

    companion object {
        const val MAX_LINK = 512
        private val formatV1 = Regex("""rdpi://v1/([0-9.]{7,15})/([1-9][0-9]{0,4})/([0-9.]{7,15})/([A-Za-z0-9_-]{108})""")
        private val formatV2 = Regex("""rdpi://v2/(udp|tcp)/([0-9.]{7,15})/([1-9][0-9]{0,4})/([0-9.]{7,15})/([A-Za-z0-9_-]{108})""")
        private val formatV3 = Regex("""rdpi://v3/tls/([0-9.]{7,15})/([1-9][0-9]{0,4})/([0-9.]{7,15})/([a-z0-9.-]{4,253})/([A-Za-z0-9_-]{108})""")

        fun parse(input: String): Profile {
            require(input.length <= MAX_LINK)
            val trimmed = input.trim()
            formatV3.matchEntire(trimmed)?.let {
                val (endpoint, port, client, sni, secret) = it.destructured
                return Profile(endpoint, port.toInt(), client, Base64.getUrlDecoder().decode(secret), true, sni)
            }
            formatV2.matchEntire(trimmed)?.let {
                val (mode, endpoint, port, client, secret) = it.destructured
                return Profile(endpoint, port.toInt(), client, Base64.getUrlDecoder().decode(secret), mode == "tcp")
            }
            val match = requireNotNull(formatV1.matchEntire(trimmed))
            val (endpoint, port, client, secret) = match.destructured
            return Profile(endpoint, port.toInt(), client, Base64.getUrlDecoder().decode(secret))
        }
    }
}

// 16-byte deployment id followed by independent A, B and E secrets.
class DeploymentKeys(val bytes: ByteArray = ByteArray(112).also(SecureRandom()::nextBytes)) {
    init { require(bytes.size == 112) }

    fun role(role: Char): ByteArray {
        val (first, second) = when (role) {
            'c' -> 16 to 80
            'r' -> 16 to 48
            'x' -> 48 to 80
            else -> error("Unknown role")
        }
        return ByteArray(81).also {
            it[0] = role.code.toByte()
            bytes.copyInto(it, 1, 0, 16)
            bytes.copyInto(it, 17, first, first + 32)
            bytes.copyInto(it, 49, second, second + 32)
        }
    }
}
