package app.rdpi

import android.content.Context
import android.net.IpPrefix
import java.net.InetAddress

// Split tunneling on Android (spec section 9, route-exclusion subset).
// The rule language mirrors the Linux client: `direct geoip:ru` or
// `direct <cidr>` per line, `#` comments. Only `direct` is implementable
// through VpnService route exclusion — Android gives no way to express
// exceptions inside excluded space or to block — so everything else is
// rejected at parse time, loudly, with a line number.
class Split(val cidrs: List<IpPrefix>, val countries: List<String>) {
    companion object {
        private val cidr4 = Regex("""(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})/(\d{1,2})""")
        private val geo = Regex("""geoip:([a-z]{2})""")

        fun parse(text: String, hasCountry: (String) -> Boolean): Split {
            val cidrs = mutableListOf<IpPrefix>()
            val countries = mutableListOf<String>()
            for ((index, raw) in text.lines().withIndex()) {
                val line = raw.substringBefore('#').trim()
                if (line.isEmpty()) continue
                val words = line.split(Regex("""\s+"""))
                require(words.size == 2 && words[0] == "direct") {
                    "строка ${index + 1}: на Android поддерживаются только правила вида «direct geoip:ru» или «direct 203.0.113.0/24»"
                }
                val target = words[1]
                val geoMatch = geo.matchEntire(target)
                val cidrMatch = cidr4.matchEntire(target)
                if (geoMatch != null) {
                    val cc = geoMatch.groupValues[1]
                    require(hasCountry(cc)) { "строка ${index + 1}: в приложении нет базы geoip для «$cc»" }
                    if (cc !in countries) countries += cc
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

        // Load one country zone file from bundled assets: plain CIDR per line.
        fun zone(context: Context, cc: String, v6: Boolean): List<IpPrefix> {
            val name = "geoip/$cc-${if (v6) "v6" else "v4"}.zone"
            val out = mutableListOf<IpPrefix>()
            context.assets.open(name).bufferedReader().forEachLine { raw ->
                val line = raw.trim()
                if (line.isEmpty()) return@forEachLine
                val parts = line.split('/')
                val addr = InetAddress.getByName(parts[0])
                out += IpPrefix(addr, parts[1].toInt())
            }
            return out
        }
    }
}
