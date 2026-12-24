package app.rdpi

import android.content.Context
import com.jcraft.jsch.ChannelExec
import com.jcraft.jsch.HostKey
import com.jcraft.jsch.HostKeyRepository
import com.jcraft.jsch.JSch
import com.jcraft.jsch.JSchException
import com.jcraft.jsch.Session
import com.jcraft.jsch.UserInfo
import java.io.ByteArrayInputStream
import java.io.OutputStream
import java.io.SequenceInputStream
import java.net.URL
import java.security.MessageDigest
import java.util.Base64
import java.util.Collections
import java.util.concurrent.TimeUnit
import javax.net.ssl.HttpsURLConnection

class SetupError(message: String) : Exception(message)

class SshTarget(val ip: String, val port: Int, val user: String, val password: ByteArray) {
    val name = "$ip:$port"
    init {
        validateServer(ip)
        require(port in 1..65535 && password.isNotEmpty())
        require(user.matches(Regex("[a-zA-Z_][a-zA-Z_0-9-]{0,31}")))
    }
}

internal class HostVerifier(
    private val endpoint: String,
    pin: String?,
    private val confirm: (String, String) -> Boolean
) : HostKeyRepository {
    var fingerprint = pin
        private set
    var failure: String? = null
        private set

    override fun check(host: String, key: ByteArray): Int {
        val hash = MessageDigest.getInstance("SHA-256").digest(key)
        val current = "SHA256:" + Base64.getEncoder().withoutPadding().encodeToString(hash)
        if (fingerprint == null) {
            if (!confirm(endpoint, current)) {
                failure = "Отпечаток SSH не подтверждён."
                return HostKeyRepository.NOT_INCLUDED
            }
            fingerprint = current
        }
        if (fingerprint != current) {
            failure = "Ключ SSH для $endpoint изменился. Соединение отклонено до передачи пароля."
            return HostKeyRepository.CHANGED
        }
        return HostKeyRepository.OK
    }

    override fun getKnownHostsRepositoryID() = "R-DPI"
    override fun getHostKey(): Array<HostKey> = emptyArray()
    override fun getHostKey(host: String?, type: String?): Array<HostKey> = emptyArray()
    override fun add(hostkey: HostKey?, ui: UserInfo?) = Unit
    override fun remove(host: String?, type: String?) = Unit
    override fun remove(host: String?, type: String?, key: ByteArray?) = Unit
}

internal fun connectSsh(target: SshTarget, verifier: HostVerifier): Session {
    val jsch = JSch()
    jsch.setHostKeyRepository(verifier)
    val session = jsch.getSession(target.user, target.ip, target.port)
    session.setConfig("StrictHostKeyChecking", "yes")
    session.setConfig("PreferredAuthentications", "password")
    session.setConfig("MaxAuthTries", "1")
    session.setPassword(target.password)
    try {
        session.connect(20_000)
        session.setServerAliveInterval(15_000)
        return session
    } catch (_: JSchException) {
        session.disconnect()
        throw SetupError(verifier.failure ?: "Не удалось войти по SSH на ${target.name}. Проверьте адрес, порт, пароль и разрешение входа по паролю.")
    } finally {
        target.password.fill(0)
    }
}

internal class BundleFiles(val script: ByteArray, val binary: ByteArray, val firewall: ByteArray)

internal class Transfer(
    private val role: String, private val peer: String, private val apply: Boolean,
    files: BundleFiles, deployment: DeploymentKeys,
    private val maskMode: Int = 0, private val cover: String = ""
) {
    init {
        require(role in setOf("r", "x", "both"))
        if (role == "both") require(peer == "127.0.0.1") else validateServer(peer)
    }

    // SSH stdin carries binary files in this exact order. Never embed a key or a password in argv.
    private val parts = linkedMapOf("install.sh" to files.script).apply {
        if (apply) {
            put("proto", files.binary)
            put("exit.nft", files.firewall)
        }
        if (role != "x") put("r.key", deployment.role('r'))
        if (role != "r") put("x.key", deployment.role('x'))
    }

    fun input() = SequenceInputStream(Collections.enumeration(parts.values.map { ByteArrayInputStream(it) }))

    fun command(sudo: Boolean): String {
        val body = buildString {
            appendLine("set -eu")
            appendLine("umask 077")
            appendLine("d=\$(mktemp -d /run/rdpi.XXXXXXXX)")
            appendLine("cd \"\$d\"")
            appendLine("trap 'rm -f ${parts.keys.joinToString(" ")}; rmdir \"\$d\"' EXIT")
            for ((name, contents) in parts) {
                appendLine("head -c ${contents.size} > $name")
                appendLine("[ \"\$(wc -c < $name)\" -eq ${contents.size} ] || exit 44")
            }
            val maskArgs = when (maskMode) {
                1 -> " tls $cover"
                2 -> " probe $cover"
                else -> ""
            }
            appendLine("/bin/sh ./install.sh ${if (apply) "apply" else "check"} $role $peer$maskArgs")
        }
        val prefix = if (sudo) "sudo -n -- " else ""
        return "$prefix/bin/sh -c '" + body.replace("'", "'\\''") + "'"
    }

    fun clear() {
        parts["r.key"]?.fill(0)
        parts["x.key"]?.fill(0)
    }
}

private val discard = object : OutputStream() {
    override fun write(b: Int) = Unit
    override fun write(b: ByteArray, off: Int, len: Int) = Unit
}

private fun execute(session: Session, target: SshTarget, transfer: Transfer) {
    val channel = session.openChannel("exec") as ChannelExec
    try {
        channel.setCommand(transfer.command(target.user != "root"))
        channel.setInputStream(transfer.input())
        channel.setOutputStream(discard)
        channel.setErrStream(discard)
        channel.connect(15_000)
        val deadline = System.nanoTime() + TimeUnit.MINUTES.toNanos(4)
        while (!channel.isClosed && System.nanoTime() < deadline) Thread.sleep(100)
        val error = when (channel.exitStatus) {
            0 -> return
            41 -> "нужны права root"
            42 -> "требуется Debian/Ubuntu x86-64 с systemd"
            43 -> "не найден /dev/net/tun"
            44 -> "файлы установки переданы не полностью"
            45 -> "найдены существующие ключи, службы или конфликт сети. Перезапись запрещена"
            46 -> "не удалось установить iproute2 и nftables"
            47 -> "служба не запустилась. Проверьте journalctl -u 'rdpi-*' на сервере"
            -1 -> "соединение прервано или истекло время установки"
            else -> "проверьте права root или sudo -n и состояние сервера"
        }
        throw SetupError("${target.name}: $error.")
    } finally {
        channel.disconnect()
        transfer.clear()
    }
}

class Provisioner(
    private val context: Context,
    private val vault: Vault,
    private val verify: (String, String) -> Boolean,
    private val report: (String) -> Unit
) {
    private fun installer(token: String?): BundleFiles {
        fun asset(name: String) = context.assets.open(name).use { it.readBytes() }
        val local = asset("install.sh")
        val script = if (token == null) local else {
            report("Проверка установщика на GitHub")
            try {
                fetchScript(token, local)
            } catch (e: SetupError) {
                throw e
            } catch (_: Exception) {
                throw SetupError("GitHub недоступен. Проверьте сеть или выберите установщик из APK.")
            }
        }
        return BundleFiles(script, asset("proto-linux-amd64"), asset("exit.nft"))
    }

    private fun fetchScript(token: String, expected: ByteArray): ByteArray {
        require(token.length in 1..512 && token.all { it.code in 33..126 })
        val url = URL("https://api.github.com/repos/Aut0iq/R-DPI/contents/linux/install.sh?ref=main")
        val conn = url.openConnection() as HttpsURLConnection
        try {
            conn.instanceFollowRedirects = false
            conn.useCaches = false
            conn.connectTimeout = 12_000
            conn.readTimeout = 15_000
            conn.setRequestProperty("User-Agent", "R-DPI-Android")
            conn.setRequestProperty("Accept", "application/vnd.github.raw+json")
            conn.setRequestProperty("Authorization", "Bearer $token")
            if (conn.responseCode != 200) throw SetupError("GitHub: нет доступа к linux/install.sh. Проверьте права токена на Aut0iq/R-DPI.")
            val remote = ByteArray(expected.size)
            val exact = conn.inputStream.use { stream ->
                var n = 0
                while (n < remote.size) {
                    val read = stream.read(remote, n, remote.size - n)
                    if (read < 0) break
                    n += read
                }
                n == remote.size && stream.read() == -1 && MessageDigest.isEqual(remote, expected)
            }
            if (!exact) throw SetupError("Скрипт на GitHub отличается от версии в APK. Установка остановлена.")
            return remote
        } finally {
            conn.disconnect()
        }
    }

    fun install(hosts: List<SshTarget>, token: String?, maskMode: Int = 0, cover: String = ""): Profile {
        require(hosts.size in 1..2 && hosts.map { it.ip }.distinct().size == hosts.size)
        val files = installer(token)
        val sessions = mutableListOf<Session>()
        val deployment = hosts.joinToString("|") { it.name }
        try {
            for (host in hosts) {
                report("Подключение по SSH · ${host.name}")
                val verifier = HostVerifier(host.name, vault.fingerprint(host.name), verify)
                sessions += connectSsh(host, verifier)
                vault.trust(host.name, requireNotNull(verifier.fingerprint))
            }
            val keys = vault.pending(deployment)
            try {
                // Check every host before modifying either. Start X before opening R.
                for (apply in listOf(false, true)) {
                    for (i in hosts.indices.reversed()) {
                        val role = when {
                            hosts.size == 1 -> "both"
                            i == 0 -> "r"
                            else -> "x"
                        }
                        val peer = if (hosts.size == 1) "127.0.0.1" else hosts[1 - i].ip
                        report("${if (apply) "Установка" else "Проверка"} · ${hosts[i].name}")
                        execute(sessions[i], hosts[i], Transfer(role, peer, apply, files, keys, maskMode, cover))
                    }
                }
                val profile = Profile(
                    hosts[0].ip, 41001, "10.77.0.2", keys.role('c'),
                    tcp = true, mask = if (maskMode > 0) cover else null,
                    orbit = OrbitHints(exit = hosts.last().ip)
                )
                vault.save(profile, deployment)
                return profile
            } finally {
                keys.bytes.fill(0)
            }
        } finally {
            sessions.forEach { it.disconnect() }
        }
    }
}
