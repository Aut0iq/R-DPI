package app.rdpi

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.security.KeyStore
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

class Vault(context: Context) {
    private val prefs = context.getSharedPreferences("rdpi", Context.MODE_PRIVATE)

    private fun cipher(name: String, iv: ByteArray? = null): Cipher {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val alias = "rdpi.profiles.v1"
        val key = store.getKey(alias, null) as? SecretKey ?: run {
            val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
            gen.init(
                KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256)
                    .build()
            )
            gen.generateKey()
        }
        return Cipher.getInstance("AES/GCM/NoPadding").apply {
            if (iv == null) init(Cipher.ENCRYPT_MODE, key)
            else init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, iv))
            updateAAD(name.toByteArray())
        }
    }

    private fun encrypt(name: String, bytes: ByteArray): String {
        val c = cipher(name)
        return Base64.getEncoder().encodeToString(c.iv + c.doFinal(bytes))
    }

    private fun read(name: String): ByteArray? {
        val data = prefs.getString(name, null) ?: return null
        val blob = Base64.getDecoder().decode(data)
        require(blob.size >= 28)
        return cipher(name, blob.copyOf(12)).doFinal(blob, 12, blob.size - 12)
    }

    // The VPN path doesn't need the separate Keystore operation for map hints.
    fun hasProfile(): Boolean = prefs.contains("profile")

    fun transportProfile(): Profile? = read("profile")?.let { Profile.parse(it.decodeToString()) }

    fun profile(): Profile? = transportProfile()?.let { profile ->
        // An unavailable map must never block VPN startup.
        val hints = runCatching { read("orbit")?.let { bytes -> OrbitHints.decode(bytes) } }.getOrNull()
        if (hints == null) profile else profile.mapped(hints)
    }

    fun save(profile: Profile, deployment: String? = null) {
        val edit = prefs.edit().putString("profile", encrypt("profile", profile.link().toByteArray()))
        if (profile.orbit == OrbitHints()) edit.remove("orbit")
        else edit.putString("orbit", encrypt("orbit", profile.orbit.encode()))
        if (deployment != null) edit.remove("pending:$deployment")
        check(edit.commit())
    }

    // Preserve exactly the same role keys if a two-host installation is interrupted.
    fun pending(deployment: String): DeploymentKeys {
        val name = "pending:$deployment"
        read(name)?.let { return DeploymentKeys(it) }
        val keys = DeploymentKeys()
        check(prefs.edit().putString(name, encrypt(name, keys.bytes)).commit())
        return keys
    }

    fun fingerprint(host: String): String? = prefs.getString("ssh:$host", null)
    fun trust(host: String, fingerprint: String) {
        check(prefs.edit().putString("ssh:$host", fingerprint).commit())
    }

    // Package names are not secret; the encryption above is only for keys and links.
    fun excluded(): Set<String> = prefs.getStringSet("excluded", emptySet()) ?: emptySet()
    fun exclude(packages: Set<String>) {
        check(prefs.edit().putStringSet("excluded", packages).commit())
    }

    // Split rules are routing policy, not credentials: stored plain like the app list.
    fun ipv6(): Boolean = prefs.getBoolean("ipv6", false)
    fun saveIpv6(enabled: Boolean) {
        prefs.edit().putBoolean("ipv6", enabled).apply()
    }

    fun split(): String = prefs.getString("split", "") ?: ""
    fun saveSplit(rules: String) {
        check(prefs.edit().putString("split", rules).commit())
    }
}
