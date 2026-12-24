package app.rdpi

import android.content.res.AssetManager
import android.os.SystemClock
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.Locale

@Composable
internal fun OrbitNavigation(selected: Int, enabled: Boolean, navigate: (Int) -> Unit) {
    HorizontalDivider(color = Ink.copy(alpha = .1f))
    Row(Modifier.widthIn(max = 510.dp).fillMaxWidth().padding(vertical = 5.dp)) {
        listOf(R.drawable.orbit_shield_check to "VPN", R.drawable.orbit_server to "Серверы",
            R.drawable.orbit_settings to "Настройки").forEachIndexed { index, (icon, label) ->
            val color = if (index == selected) Lime else Muted
            Column(Modifier.weight(1f).selectable(index == selected, enabled, Role.Tab) { navigate(index) }
                .heightIn(min = 56.dp), horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center) {
                Icon(painterResource(icon), null, Modifier.size(22.dp), tint = color)
                Text(label, color = color, fontSize = 12.sp, fontWeight = FontWeight.Medium)
            }
        }
    }
}

@Composable
internal fun OrbitHeader(profile: Profile?, hasKey: Boolean, qr: () -> Unit, settings: () -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Image(painterResource(R.drawable.orbit_logo), null, Modifier.size(34.dp).clip(RoundedCornerShape(10.dp)))
        Spacer(Modifier.width(10.dp))
        Text("R-DPI", fontSize = 23.sp, fontWeight = FontWeight.ExtraBold, letterSpacing = (-1).sp)
        Spacer(Modifier.weight(1f))
        if (profile != null) {
            OutlinedButton(onClick = settings, contentPadding = PaddingValues(horizontal = 13.dp)) {
                Text(if (!profile.tcp) "UDP" else if (profile.mask == null) "TCP" else "TCP·TLS",
                    color = Ink, fontSize = 13.sp)
                Icon(painterResource(R.drawable.orbit_chevron_down), null, Modifier.size(16.dp), tint = Ink)
            }
        }
        if (hasKey) IconButton(onClick = qr) {
            Icon(painterResource(R.drawable.orbit_qr_code), "Ключ и QR-код", tint = Ink)
        }
    }
}

@Composable
internal fun OrbitAction(label: String, enabled: Boolean, click: () -> Unit) {
    Button(onClick = click, enabled = enabled, shape = CircleShape,
        modifier = Modifier.fillMaxWidth().heightIn(min = 58.dp)) {
        Icon(painterResource(R.drawable.orbit_power), null, Modifier.size(22.dp))
        Spacer(Modifier.width(10.dp))
        Text(label, fontWeight = FontWeight.Bold, fontSize = 17.sp)
    }
}

@Composable
private fun Rate(download: Boolean, bps: Double) {
    Column {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(painterResource(if (download) R.drawable.orbit_arrow_down_left else R.drawable.orbit_arrow_up_right),
                null, Modifier.size(18.dp), tint = Lime)
            Text(if (download) " Загрузка" else " Отправка", color = Muted, fontSize = 13.sp)
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(String.format(Locale("ru"), if (bps >= 100e6) "%.0f" else "%.2f", bps / 1e6),
                color = Ink, fontWeight = FontWeight.Bold, fontSize = 25.sp)
            Text(" Мбит/с", color = Muted, fontSize = 12.sp)
        }
    }
}

@Composable
private fun SessionTime(since: Long) {
    var now by remember(since) { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    LaunchedEffect(since) {
        while (since != 0L) {
            delay(1000)
            now = SystemClock.elapsedRealtime()
        }
    }
    val seconds = if (since == 0L) 0 else ((now - since) / 1000).coerceAtLeast(0)
    Text(String.format(Locale.ROOT, "%02d:%02d:%02d", seconds/3600, seconds/60%60, seconds%60),
        color = Muted, fontFamily = FontFamily.Monospace, fontSize = 14.sp)
}

@Composable
internal fun OrbitRoute(profile: Profile?, status: TunnelState, editable: Boolean, model: ClientModel) {
    val context = LocalContext.current
    val traffic by TunnelService.traffic.collectAsStateWithLifecycle()
    val clientIp by ClientAddress.value.collectAsStateWithLifecycle()
    val route by key(profile, clientIp) {
        produceState(Route()) {
            value = withContext(Dispatchers.IO) {
                val hints = profile?.orbit ?: OrbitHints()
                val assets = context.assets
                val db = runCatching {
                    OrbitDb(assets.open("orbit/cities.idx").use { it.readBytes() }) {
                        assets.open("orbit/cities.orbit", AssetManager.ACCESS_RANDOM)
                    }
                }.getOrNull()
                fun point(ip: String, pin: String) = Place.parse(pin) ?: runCatching { db?.lookup(ip) }.getOrNull()
                Route(point(profile?.entry.orEmpty(), hints.relayPin), point(hints.exit, hints.exitPin), point(clientIp, ""))
            }
        }
    }
    val online = status == TunnelState.UP
    var showRoute by remember(profile) { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (!online && status.active) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
            else Box(Modifier.size(9.dp).background(if (online) Lime else Muted, CircleShape))
            Spacer(Modifier.width(10.dp))
            Text(status.label, color = Ink, fontSize = if (status.label.length > 16) 21.sp else 30.sp,
                lineHeight = 36.sp, fontWeight = FontWeight.Bold, letterSpacing = (-.8).sp)
        }
        SessionTime(if (online) traffic.since else 0)
    }
    OrbitGlobe(route, online)
    if (profile != null) {
        Surface(onClick = { showRoute = true }, enabled = editable, shape = RoundedCornerShape(20.dp),
            color = Raised, modifier = Modifier.fillMaxWidth()) {
            Column(Modifier.padding(horizontal = 16.dp, vertical = 10.dp)) {
                if (editable) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Маршрут", Modifier.weight(1f), color = Muted, fontSize = 13.sp)
                        Icon(painterResource(R.drawable.orbit_chevron_right), null, Modifier.size(18.dp), tint = Muted)
                    }
                    Hop("Телефон", clientIp, route.client)
                    Hop("Релей", profile.entry, route.relay)
                    Hop("Выход", profile.orbit.exit, route.exit)
                } else {
                    Text("Проверьте адрес релея", color = Muted, fontSize = 13.sp)
                    Text("${profile.entry}:${profile.port}", color = Ink, fontSize = 16.sp)
                }
            }
        }
        if (editable) {
            Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), horizontalArrangement = Arrangement.SpaceEvenly,
                verticalAlignment = Alignment.CenterVertically) {
                Rate(true, if (online) traffic.rx else 0.0)
                VerticalDivider(Modifier.height(38.dp), color = Ink.copy(alpha = .12f))
                Rate(false, if (online) traffic.tx else 0.0)
            }
        }
        if (showRoute) MapDetails(profile, route, clientIp, status, { showRoute = false }) { hints, ip ->
            fun finish() {
                if (ip != clientIp) ClientAddress.remember(ip)
                showRoute = false
            }
            if (hints == profile.orbit) finish() else model.save(profile.mapped(hints)) { finish() }
        }
    } else Text("Добавьте ключ или настройте свой сервер.", color = Muted)
}

@Composable
private fun Hop(label: String, ip: String, place: Place?) {
    Row(Modifier.fillMaxWidth().heightIn(min = 29.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(place?.flag ?: "○", Modifier.width(30.dp), color = Muted, fontSize = 17.sp)
        Text(label, Modifier.weight(1f), fontSize = 15.sp, fontWeight = FontWeight.Medium, color = Ink)
        Text(ip.ifBlank { "Указать" }, fontFamily = FontFamily.Monospace, fontSize = 13.sp,
            color = if (ip.isBlank()) Lime else Ink)
    }
}

@Composable
private fun MapDetails(profile: Profile, route: Route, clientIp: String, status: TunnelState,
                       close: () -> Unit, save: (OrbitHints, String) -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var ip by remember(clientIp) { mutableStateOf(clientIp) }
    var measuring by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf(false) }
    val validIp = ip.isBlank() || runCatching { validateServer(ip.trim()) }.isSuccess
    var exit by remember { mutableStateOf(profile.orbit.exit) }
    var relayPin by remember { mutableStateOf(profile.orbit.relayPin) }
    var exitPin by remember { mutableStateOf(profile.orbit.exitPin) }
    var manual by remember { mutableStateOf(relayPin.isNotBlank() || exitPin.isNotBlank()) }
    val valid = exit.isBlank() || runCatching { validateServer(exit.trim()) }.isSuccess
    fun bad(s: String) = s.isNotBlank() && Place.parse(s) == null
    AlertDialog(onDismissRequest = close, title = { Text("Карта маршрута") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(ip, { ip = it.take(15); error = false }, enabled = !measuring,
                    label = { Text("Мой IPv4 до VPN") }, isError = !validIp, singleLine = true)
                if (ip == clientIp) route.client?.let { Text(it.name + "   " + it.label(), color = Muted) }
                if (!status.active) {
                    TextButton(onClick = {
                        measuring = true
                        error = false
                        scope.launch {
                            try {
                                ip = ClientAddress.measure(context)
                            } catch (_: Exception) {
                                error = true
                            } finally {
                                measuring = false
                            }
                        }
                    }, enabled = !measuring) { Text(if (measuring) "Проверка…" else "Определить через ipify.org") }
                    if (error) Text("Нет ответа. Проверьте сеть или введите IPv4 вручную.", color = MaterialTheme.colorScheme.error)
                }
                Text(if (status.active) "Показан адрес до VPN. Переподключение его не меняет. Для обновления откройте приложение без VPN."
                    else "При открытии без VPN ipify.org видит внешний IP. Адрес хранится в памяти и не меняется при переподключении.",
                    color = Muted, fontSize = 12.sp, lineHeight = 16.sp)
                Text("Релей   ${profile.entry}:${profile.port}", fontWeight = FontWeight.Bold)
                Text(route.relay?.let { it.name + "   " + it.label() } ?: "Координаты неизвестны", color = Muted)
                OutlinedTextField(exit, { exit = it.take(15); exitPin = "" },
                    label = { Text("IPv4 выхода") }, isError = !valid, singleLine = true)
                if (exit == profile.orbit.exit) route.exit?.let { Text(it.name + "   " + it.label(), color = Muted) }
                Text("Адрес нужен только для карты. Он не меняет VPN и не попадает в QR-код.")
                TextButton(onClick = { manual = !manual }) { Text(if (manual) "Скрыть координаты" else "Уточнить координаты") }
                if (manual) {
                    Text("Код страны, широта и долгота через пробел. Например, FI 60.17 24.94. Очистите поле для автоопределения.")
                    OutlinedTextField(relayPin, { relayPin = it.take(45) }, singleLine = true,
                        label = { Text("Точка релея") }, isError = bad(relayPin))
                    OutlinedTextField(exitPin, { exitPin = it.take(45) }, singleLine = true,
                        label = { Text("Точка выхода") }, isError = bad(exitPin))
                }
                Text("Приблизительно по IP. DB-IP.com, CC BY 4.0, декабрь 2026. Поправки VDSka. Карта Natural Earth.",
                    color = Muted, fontSize = 12.sp, lineHeight = 16.sp)
            }
        },
        confirmButton = { TextButton({ save(OrbitHints(exit.trim(), relayPin.trim(), exitPin.trim()), ip.trim()) },
            enabled = !measuring && validIp && valid && !bad(relayPin) && !bad(exitPin)) { Text("Сохранить") } },
        dismissButton = { TextButton(close) { Text("Отмена") } })
}
