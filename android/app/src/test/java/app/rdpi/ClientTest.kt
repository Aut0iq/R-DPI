package app.rdpi

import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.RGBLuminanceSource
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import com.google.zxing.qrcode.QRCodeWriter
import com.jcraft.jsch.HostKeyRepository
import org.junit.Assert.*
import org.junit.Test
import java.util.Base64

class ClientTest {
    private val keys = DeploymentKeys(ByteArray(112) { it.toByte() })
    private val profile = Profile("203.0.113.9", 41001, "10.77.0.2", keys.role('c'))

    @Test fun qrRoundTripPreservesEndpointAndClientKey() {
        val bitmap = QRCodeWriter().encode(profile.link(), BarcodeFormat.QR_CODE, 512, 512)
        val pixels = IntArray(512 * 512) { if (bitmap[it % 512, it / 512]) 0xff000000.toInt() else -1 }
        val source = RGBLuminanceSource(512, 512, pixels)
        val scan = QRCodeReader().decode(BinaryBitmap(HybridBinarizer(source))).text
        val result = Profile.parse(scan)
        assertEquals("203.0.113.9", result.entry)
        assertEquals(41001, result.port)
        assertEquals(0x0a4d0002, result.clientIp)
        assertArrayEquals(keys.role('c'), result.key)
    }

    @Test fun acceptsV2AndLongV3Links() {
        assertEquals(profile.link(), Profile.parse(profile.link()).link())
        val host = ("a".repeat(60) + ".").repeat(3) + "example.org"
        val link = Profile(profile.entry, profile.port, profile.address, profile.key, true, host).link()
        assertTrue(link.length in 257..Profile.MAX_LINK)
        assertEquals(link, Profile.parse(link).link())
        assertThrows(IllegalArgumentException::class.java) {
            Profile.parse(link.padEnd(Profile.MAX_LINK + 1))
        }
    }

    @Test fun refusesServerKeysAndInvalidRoutes() {
        val link = profile.link()
        val r = Base64.getUrlEncoder().encodeToString(keys.role('r'))
        listOf(
            link.substringBeforeLast('/') + "/$r", link.dropLast(2), link + "?untrusted",
            link.replace("41001", "65536"), link.replace("10.77.0.2", "8.8.8.8"),
            link.replace("203.0.113.9", "127.0.0.1"), link.replace("v2/", "v9/")
        ).forEach { invalid -> assertThrows(IllegalArgumentException::class.java) { Profile.parse(invalid) } }
    }

    @Test fun separateServersReceiveOnlyTheirOwnSecrets() {
        val c = keys.role('c')
        val r = keys.role('r')
        val x = keys.role('x')
        assertArrayEquals(c.copyOfRange(17, 49), r.copyOfRange(17, 49))
        assertArrayEquals(r.copyOfRange(49, 81), x.copyOfRange(17, 49))
        assertArrayEquals(c.copyOfRange(49, 81), x.copyOfRange(49, 81))
        val bundle = BundleFiles(byteArrayOf(7), byteArrayOf(8), byteArrayOf(9))
        for ((role, body) in listOf("r" to r, "x" to x, "both" to r + x)) {
            val peer = if (role == "both") "127.0.0.1" else "192.0.2.2"
            val part = Transfer(role, peer, true, bundle, keys)
            assertArrayEquals(byteArrayOf(7, 8, 9) + body, part.input().readBytes())
            assertFalse(part.command(false).contains("c.key"))
            assertFalse(part.command(false).contains(profile.link()))
            part.clear()
        }
        assertThrows(IllegalArgumentException::class.java) {
            Transfer("r", "192.0.2.1; echo error", true, bundle, keys)
        }
    }

    @Test fun rejectsUnknownOrChangedSshKeyBeforeTrust() {
        val key = byteArrayOf(1, 2, 3)
        val refused = HostVerifier("test", null) { _, _ -> false }
        assertEquals(HostKeyRepository.NOT_INCLUDED, refused.check("test", key))
        val first = HostVerifier("test", null) { _, hash -> hash.startsWith("SHA256:") }
        assertEquals(HostKeyRepository.OK, first.check("test", key))
        val saved = HostVerifier("test", first.fingerprint) { _, _ -> error("unexpected trust prompt") }
        assertEquals(HostKeyRepository.OK, saved.check("test", key))
        assertEquals(HostKeyRepository.CHANGED, saved.check("test", byteArrayOf(4)))
    }
}
