package app.rdpi

import android.content.Context
import android.net.IpPrefix
import java.net.InetAddress
import java.util.concurrent.ConcurrentHashMap

// Split tunneling on Android (spec section 9, route-exclusion subset).
// The rule language mirrors the Linux client: `direct geoip:ru` or
// `direct <cidr>` per line, `#` comments. Only `direct` is implementable
// through VpnService route exclusion — Android gives no way to express
// exceptions inside excluded space or to block — so everything else is
// rejected at parse time, loudly, with a line number.
class Split(val cidrs: List<IpPrefix>, val countries: List<String>) {
    // The usual single-country policy needs no per-connection 10k-entry set.
    // A mixed policy is always rebuilt from this exact parse of the rules.
    fun exclusions(context: Context): Collection<IpPrefix> {
        if (cidrs.isEmpty() && countries.size == 1) return country(context, countries.single())
        val result = LinkedHashSet(cidrs)
        for (cc in countries) result.addAll(country(context, cc))
        return result
    }

    companion object {
        private val cidr4 = Regex("""(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})/(\d{1,2})""")
        private val geo = Regex("""geoip:([a-z]{2})""")
        private val whitespace = Regex("""\s+""")
        private val directive = Regex("""direct\s+geoip:([a-z]{2})""")

        fun parse(text: String, hasCountry: (String) -> Boolean): Split {
            val cidrs = mutableListOf<IpPrefix>()
            val countries = mutableListOf<String>()
            for ((index, raw) in text.lineSequence().withIndex()) {
                val line = raw.substringBefore('#').trim()
                if (line.isEmpty()) continue
                val words = line.split(whitespace)
                require(words.size == 2 && words[0] == "direct") {
                    "строка ${index + 1}: на Android поддерживаются только правила вида «direct geoip:ru» или «direct 203.0.113.0/24»"
                }
                val target = words[1]
                val geoMatch = geo.matchEntire(target)
                val cidrMatch = cidr4.matchEntire(target)
                if (geoMatch != null) {
                    val cc = geoMatch.groupValues[1]
                    if (cc !in countries) {
                        require(hasCountry(cc)) { "строка ${index + 1}: в приложении нет базы geoip для «$cc»" }
                        countries += cc
                    }
                } else if (cidrMatch != null) {
                    val g = cidrMatch.groupValues
                    val len = g[5].toInt()
                    require(len <= 32 && g.subList(1, 5).all { p -> p.toInt() <= 255 }) {
                        "строка ${index + 1}: некорректный CIDR"
                    }
                    cidrs += IpPrefix(InetAddress.getByName(g.subList(1, 5).joinToString(".")), len)
                } else if (target.contains('/') && target.substringBefore('/').contains(':')) {
                    val parts = target.split('/')
                    require(parts.size == 2) { "строка ${index + 1}: некорректный CIDR" }
                    val len = parts[1].toIntOrNull()
                    require(len != null && len in 0..128) { "строка ${index + 1}: некорректная длина префикса" }
                    val addr = runCatching { InetAddress.getByName(parts[0]) }.getOrNull()
                    require(addr != null && addr.address.size == 16) { "строка ${index + 1}: некорректный IPv6" }
                    cidrs += IpPrefix(addr, len!!)
                } else {
                    throw IllegalArgumentException("строка ${index + 1}: неизвестная цель «$target»")
                }
            }
            return Split(cidrs, countries)
        }

        // Cache parsed APK assets only. No Context, active interface, profile
        // or manual rule is retained. An application update starts a new process.
        private val zones = ConcurrentHashMap<String, List<IpPrefix>>()

        fun hasCountry(context: Context, cc: String): Boolean {
            if (zones.containsKey(cc)) return true
            return runCatching {
                context.assets.open("geoip/$cc-v4.zone").close()
                context.assets.open("geoip/$cc-v6.zone").close()
            }.isSuccess
        }

        private fun country(context: Context, cc: String): List<IpPrefix> =
            zones.computeIfAbsent(cc) {
                val result = LinkedHashSet<IpPrefix>()
                readZone(context, cc, false, result)
                readZone(context, cc, true, result)
                // Publish only after both families were read in full. Keep
                // the compact list, not the hash table used to deduplicate it.
                java.util.Collections.unmodifiableList(ArrayList(result))
            }

        private fun readZone(context: Context, cc: String, v6: Boolean, out: MutableSet<IpPrefix>) {
            val name = "geoip/$cc-${if (v6) "v6" else "v4"}.zone"
            context.assets.open(name).bufferedReader().forEachLine { raw ->
                if (Thread.currentThread().isInterrupted) throw InterruptedException()
                val line = raw.trim()
                if (line.isEmpty()) return@forEachLine
                val slash = line.indexOf('/')
                require(slash > 0)
                val host = line.substring(0, slash)
                val addr = if (android.os.Build.VERSION.SDK_INT >= 29) {
                    android.net.InetAddresses.parseNumericAddress(host)
                } else {
                    require(host.all { it in "0123456789abcdefABCDEF:." })
                    InetAddress.getByName(host)
                }
                require(addr.address.size == if (v6) 16 else 4)
                out += IpPrefix(addr, line.substring(slash + 1).toInt())
            }
        }

        fun prepareCountries(context: Context, rules: String) {
            if (android.os.Build.VERSION.SDK_INT < 33 || rules.isBlank()) return
            // Parse only exact GeoIP directives. The service always parses
            // the complete current policy again, including manual CIDRs.
            for (raw in rules.lineSequence()) {
                val line = raw.substringBefore('#').trim()
                val cc = directive.matchEntire(line)?.groupValues?.get(1) ?: continue
                country(context, cc)
            }
        }
    }
}
