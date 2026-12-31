package app.rdpi


import android.Manifest
import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.net.VpnService
import android.os.Build
import android.os.Bundle
import android.os.PersistableBundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.SecureFlagPolicy
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.google.zxing.BarcodeFormat
import com.google.zxing.EncodeHintType
import com.google.zxing.qrcode.QRCodeWriter
import com.journeyapps.barcodescanner.CaptureActivity
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions

internal val Pine = Color(0xFF103B34)
internal val Lime = Color(0xFFD3F971)

internal class Palette(
    val background: Color, val text: Color, val muted: Color, val outline: Color,
    val segmentTrack: Color, val segmentActive: Color, val messageBg: Color, val raised: Color,
    val primary: Color
)

private val OrbitPalette = Palette(
    background = Color(0xFF0B211E), text = Color(0xFFF4FAF6), muted = Color(0xFFA3B8B2),
    outline = Color(0xFF536F68), segmentTrack = Color(0xFF17332E), segmentActive = Color(0xFF305248),
    messageBg = Color(0xFF203A34), raised = Color(0xFF17332E), primary = Lime
)

internal val LocalPalette = compositionLocalOf { OrbitPalette }
internal val Paper: Color @Composable get() = LocalPalette.current.background
internal val Ink: Color @Composable get() = LocalPalette.current.text
internal val Muted: Color @Composable get() = LocalPalette.current.muted
private val SegmentTrack: Color @Composable get() = LocalPalette.current.segmentTrack
private val SegmentActive: Color @Composable get() = LocalPalette.current.segmentActive
private val MessageBg: Color @Composable get() = LocalPalette.current.messageBg
internal val Raised: Color @Composable get() = LocalPalette.current.raised

class QrActivity : CaptureActivity() {
    override fun onCreate(state: Bundle?) {
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        super.onCreate(state)
    }
}

class MainActivity : ComponentActivity() {
    private val model by viewModels<ClientModel>()

    override fun onStart() {
        super.onStart()
        if (model.newOpening) {
            model.newOpening = false
            ClientAddress.opened(this)
        }
    }

    override fun onStop() {
        if (!isChangingConfigurations && !model.externalDialog) model.newOpening = true
        super.onStop()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(SystemBarStyle.dark(0), SystemBarStyle.dark(0))
        setContent {
            val palette = OrbitPalette
            val base = darkColorScheme()
            MaterialTheme(colorScheme = base.copy(
                primary = palette.primary, onPrimary = Pine,
                background = palette.background, surface = palette.raised,
                onSurface = palette.text, onBackground = palette.text, outline = palette.outline
            )) {
                CompositionLocalProvider(LocalPalette provides palette, LocalContentColor provides palette.text) { Home(model) }
            }
        }
    }
}

@Composable
internal fun Segments(labels: List<String>, selected: Int, enabled: Boolean, choose: (Int) -> Unit) {
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp)).background(SegmentTrack).padding(4.dp)) {
        labels.forEachIndexed { index, label ->
            val active = index == selected
            Box(
                Modifier.weight(1f).clip(RoundedCornerShape(14.dp))
                    .background(if (active) SegmentActive else Color.Transparent)
                    .selectable(active, enabled, Role.Tab) { choose(index) }
                    .heightIn(min = 48.dp).padding(horizontal = 5.dp, vertical = 8.dp),
                contentAlignment = Alignment.Center
            ) {
                Text(label, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center,
                    color = if (active) Ink else Muted)
            }
        }
    }
}

@Composable
internal fun Action(text: String, enabled: Boolean = true, click: () -> Unit) {
    Button(onClick = click, enabled = enabled, shape = RoundedCornerShape(18.dp),
        modifier = Modifier.fillMaxWidth().heightIn(min = 58.dp)) {
        Text(text, fontSize = 17.sp, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun Home(model: ClientModel) {
    val status by TunnelService.state.collectAsStateWithLifecycle()
    val busy = model.progress != null
    val activity = requireNotNull(LocalActivity.current)
    var sensitive by remember { mutableStateOf(false) }
    DisposableEffect(model.tab, sensitive) {
        if (model.tab == 1 || sensitive) activity.window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        onDispose { activity.window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE) }
    }
    fun navigate(tab: Int) {
        if (busy) return
        model.tab = tab
        model.message = ""
        sensitive = false
    }
    BackHandler(enabled = model.tab != 0 && !busy) { navigate(0) }
    Column(
        Modifier.fillMaxSize().background(Paper).safeDrawingPadding().imePadding(),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Column(
            Modifier.widthIn(max = 510.dp).fillMaxWidth().weight(1f)
                .verticalScroll(key(model.tab) { rememberScrollState() })
                .padding(horizontal = 22.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)
        ) {
            if (model.message.isNotEmpty()) {
                Text(model.message, color = Ink, modifier = Modifier.fillMaxWidth()
                    .background(MessageBg, RoundedCornerShape(14.dp)).padding(14.dp))
            }
            when (model.tab) {
                0 -> Connection(model, status) { sensitive = it }
                1 -> SetupForm(model, status.active)
                else -> Settings(model, status)
            }
        }
        OrbitNavigation(model.tab, !busy, ::navigate)
    }
    model.question?.let { question ->
        AlertDialog(
            onDismissRequest = { question.answer.complete(false) },
            title = { Text("Проверка SSH") },
            text = { Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
                Text(question.host, fontWeight = FontWeight.Bold)
                Text("Сверьте отпечаток ключа сервера с консолью провайдера до передачи пароля.")
                Text(question.fingerprint, fontFamily = FontFamily.Monospace, fontSize = 14.sp)
            } },
            confirmButton = { TextButton({ question.answer.complete(true) }) { Text("Отпечаток совпадает") } },
            dismissButton = { TextButton({ question.answer.complete(false) }) { Text("Отмена") } }
        )
    }
}

@Composable
private fun Connection(model: ClientModel, status: TunnelState, markSensitive: (Boolean) -> Unit) {
    val context = LocalContext.current
    val saved = model.profile
    var input by remember { mutableStateOf("") }
    var editing by remember { mutableStateOf(false) }
    var showQr by remember { mutableStateOf(false) }
    var replace by remember { mutableStateOf<Profile?>(null) }
    val service = Intent(context, TunnelService::class.java)
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        model.externalDialog = false
        if (it.resultCode == Activity.RESULT_OK) context.startForegroundService(TunnelService.startIntent(context))
        else model.message = "Android не разрешил запуск VPN."
    }
    fun prepare() {
        val intent = VpnService.prepare(context)
        if (intent != null) {
            model.externalDialog = true
            permission.launch(intent)
        } else context.startForegroundService(TunnelService.startIntent(context))
    }
    val notifications = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        model.externalDialog = false
        prepare()
    }
    fun connect() {
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            model.externalDialog = true
            notifications.launch(Manifest.permission.POST_NOTIFICATIONS)
        } else prepare()
    }
    fun save(candidate: Profile) {
        model.save(candidate) {
            input = ""
            editing = false
            markSensitive(false)
            connect()
        }
    }
    val scanner = rememberLauncherForActivityResult(ScanContract()) { result ->
        model.externalDialog = false
        result.contents?.let {
            if (runCatching { Profile.parse(it) }.isSuccess) {
                input = it.trim()
                markSensitive(true)
                model.message = "QR-код прочитан. Проверьте адрес узла и нажмите «Подключиться»."
            } else model.message = "Это не ключ R-DPI."
        }
    }
    val importing = !status.active && (editing || saved == null)
    val candidate = remember(input) { runCatching { Profile.parse(input) }.getOrNull() }
    val profile = if (importing) candidate else saved
    OrbitHeader(profile, !importing && saved != null, { showQr = true }) { model.tab = 2 }
    OrbitRoute(profile, status, !importing, model)
    if (importing) {
        OutlinedTextField(
            value = input, onValueChange = {
                input = it.take(Profile.MAX_LINK)
                markSensitive(input.isNotEmpty())
                model.message = ""
            }, modifier = Modifier.fillMaxWidth(), singleLine = true, shape = RoundedCornerShape(16.dp),
            label = { Text("Ключ подключения") }, placeholder = { Text("rdpi://…") },
            visualTransformation = PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
            isError = input.isNotBlank() && candidate == null,
            supportingText = if (input.isNotBlank() && candidate == null) {
                { Text("Нужен полный ключ rdpi://…") }
            } else null
        )
        OutlinedButton(onClick = {
            model.externalDialog = true
            scanner.launch(ScanOptions().setCaptureActivity(QrActivity::class.java)
                .setDesiredBarcodeFormats(ScanOptions.QR_CODE).setBeepEnabled(false)
                .setBarcodeImageEnabled(false).setOrientationLocked(false)
                .setPrompt("Наведите камеру на QR-код R-DPI"))
        }, modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp), shape = RoundedCornerShape(16.dp)) {
            Text("Сканировать QR-код")
        }
    }
    OrbitAction(if (status.active) "Отключиться" else "Подключиться", !importing || candidate != null) {
        when {
            status.active -> context.startService(Intent(context, TunnelService::class.java).setAction(TunnelService.STOP))
            !importing -> connect()
            candidate != null && saved != null -> replace = candidate
            candidate != null -> save(candidate)
        }
    }
    if (saved != null) {
        if (status == TunnelState.UP) ReconnectButton()
        if (!status.active) TextButton(onClick = {
            input = ""
            markSensitive(false)
            editing = !editing
            model.message = ""
        }, modifier = Modifier.fillMaxWidth()) { Text(if (editing) "Отменить" else "Другой ключ") }
        if (showQr) QrDialog(saved) { showQr = false }
    }
    replace?.let { profile ->
        AlertDialog(onDismissRequest = { replace = null }, title = { Text("Заменить профиль?") },
            text = { Text("Сохранённый ключ будет заменён ключом для ${profile.entry}.") },
            confirmButton = { TextButton({ replace = null; save(profile) }) { Text("Заменить") } },
            dismissButton = { TextButton({ replace = null }) { Text("Отмена") } })
    }
}

@Composable
private fun ReconnectButton() {
    val context = LocalContext.current
    val meter = TunnelService.traffic.collectAsStateWithLifecycle()
    // Speed changes should not recompose the screen just to keep the
    // connection identity captured by this button up to date.
    val shownSession = remember(meter) {
        androidx.compose.runtime.derivedStateOf { meter.value.since }
    }.value
    TextButton(onClick = {
        context.startService(Intent(context, TunnelService::class.java)
            .setAction(TunnelService.RECONNECT)
            .putExtra("since", shownSession))
    }, enabled = shownSession > 0L, modifier = Modifier.fillMaxWidth()) {
        Text("Переподключиться без смены маршрутов")
    }
}

@Composable
private fun Settings(model: ClientModel, status: TunnelState) {
    val context = LocalContext.current
    val saved = model.profile
    Text("Настройки", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
    Text("R-DPI " + BuildConfig.VERSION_NAME, color = Muted)
    if (saved != null) {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            val form = if (!saved.tcp) 0 else if (saved.mask == null) 1 else 2
            Segments(listOf("UDP", "TCP", "TCP·TLS"), form, !status.active) { choice ->
                if (choice != form) {
                    val updated = when (choice) {
                        0 -> Profile(saved.entry, saved.port, saved.address, saved.key, false, null)
                        1 -> Profile(saved.entry, saved.port, saved.address, saved.key, true, null)
                        else -> Profile(saved.entry, saved.port, saved.address, saved.key, true,
                            saved.mask ?: "invocation.ru")
                    }
                    model.save(updated.mapped(saved.orbit)) {}
                }
            }
            Text(
                if (status.active) "Транспорт переключается при отключённом VPN."
                else when (form) {
                    0 -> "UDP — самый быстрый, но некоторые сети его душат."
                    1 -> "TCP — проходит там, где UDP задушен, но виден как шум."
                    else -> "TCP в форме TLS 1.3 — для сетей с агрессивным DPI. Чужие зонды сервер проксирует на сайт прикрытия."
                },
                color = Muted, style = MaterialTheme.typography.bodyMedium
            )
        }
    }
    var showApps by remember { mutableStateOf(false) }
    var excluded by remember { mutableStateOf(Vault(context).excluded()) }
    TextButton({ showApps = true }) {
        Text(if (excluded.isEmpty()) "Приложения напрямую" else "Приложения напрямую (${excluded.size})")
    }
    if (showApps) DirectApps(excluded, status.active, { chosen ->
        excluded = chosen
        showApps = false
    }) { showApps = false }
    var ipv6 by remember { mutableStateOf(Vault(context).ipv6()) }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text("IPv6 через VPN")
            Text(if (ipv6) "Требуется поддержка IPv6 на выходном сервере."
                else "IPv6 заблокирован в туннеле. Исключения действуют.",
                color = Muted, style = MaterialTheme.typography.bodyMedium)
        }
        Switch(checked = ipv6, enabled = !status.active, onCheckedChange = {
            Vault(context).saveIpv6(it)
            ipv6 = it
        })
    }
    var showSplit by remember { mutableStateOf(false) }
    var split by remember { mutableStateOf(Vault(context).split()) }
    TextButton({ showSplit = true }) {
        Text(if (split.isBlank()) "Split-правила" else "Split-правила (вкл)")
    }
    if (showSplit) SplitRules(split, status.active, { rules ->
        Vault(context).saveSplit(rules)
        model.prepareCountries()
        split = rules
        showSplit = false
    }) { showSplit = false }
    Text("DNS идёт через VPN. Прямые исключения задаются выше. Один ключ рассчитан на одно активное устройство.",
        color = Muted, style = MaterialTheme.typography.bodyMedium)
    if (status.active) ConnectionDetails()
    if (status.active && saved != null && (saved.tcp || saved.mask != null)) {
        UploadDetails()
    }
}

@Composable
private fun ConnectionDetails() {
    var expanded by remember { mutableStateOf(false) }
    TextButton(onClick = { expanded = !expanded }) {
        Text(if (expanded) "Скрыть этапы подключения" else "Этапы подключения")
    }
    if (!expanded) return
    val sample by TunnelService.timings.collectAsStateWithLifecycle()
    val timing = sample
    if (timing == null) {
        Text("Ждём установки VPN в Android", color = Muted)
        return
    }
    Surface(color = Raised, shape = RoundedCornerShape(18.dp), modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Запуск VPN", color = Ink, fontWeight = FontWeight.SemiBold)
            Metric("До первого READY", timing.firstReadyMs?.let { "$it мс" } ?: "—")
            timing.firstReadyAttempt?.let { Metric("Успешная попытка", it.toString()) }
            HorizontalDivider(color = Muted.copy(alpha = .2f))
            Metric("Запуск службы и потока", "${timing.workerMs} мс")
            Metric("Чтение профиля", "${timing.profileMs} мс")
            Metric("Подготовка интерфейса", "${timing.builderMs} мс")
            Metric("Загрузка правил", "${timing.loadRulesMs} мс")
            Metric("Прямых маршрутов", timing.excludedRoutes.toString())
            Metric("Добавление исключений", "${timing.applyRulesMs} мс")
            Metric("Ожидание адреса телефона", "${timing.addressWaitMs} мс")
            Metric("Установка VPN в Android", "${timing.establishMs} мс")
            Metric("До уведомления о сети VPN", timing.defaultVpnMs?.let { "$it мс" } ?: "—")
            timing.latestReadyAttempt?.let { attempt ->
                HorizontalDivider(color = Muted.copy(alpha = .2f))
                Text("Последнее подключение · № $attempt", color = Ink, fontWeight = FontWeight.SemiBold)
                Metric("Открытие сокета", "${timing.socketMs} мс")
                Metric("До READY после сокета", "${timing.handshakeMs} мс")
            }
            if (timing.handovers > 0) Metric("Перезапусков при смене сети", timing.handovers.toString())
            if (timing.manualRestarts > 0) Metric("Ручных переподключений", timing.manualRestarts.toString())
            timing.lastFailure?.let { last ->
                HorizontalDivider(color = Muted.copy(alpha = .2f))
                Text("Последнее завершение · № ${last.number}", color = Ink, fontWeight = FontWeight.SemiBold)
                Text("${last.stage.label} · ${last.label}", color = Muted)
                Metric("От начала попытки", "${last.elapsedMs} мс")
            }
            Text("Первый READY отсчитывается от команды запуска VPN. Android может сообщить о сети параллельно с подключением.",
                color = Muted, style = MaterialTheme.typography.bodySmall)
        }
    }
}

@Composable
private fun UploadDetails() {
    var expanded by remember { mutableStateOf(false) }
    TextButton(onClick = { expanded = !expanded }) {
        Text(if (expanded) "Скрыть статистику отправки" else "Статистика отправки")
    }
    if (!expanded) return
    val sample by TunnelService.upload.collectAsStateWithLifecycle()
    val marker by TunnelService.uploadMarker.collectAsStateWithLifecycle()
    val latest = sample
    if (latest == null) {
        Text("Ждём данные туннеля", color = Muted)
        return
    }
    val start = marker
    val interval = start?.let { latest.after(it) }
    val stats = interval ?: latest
    val wait = stats.averageWaitMs?.let {
        String.format(java.util.Locale("ru"), "%.1f мс", it)
    } ?: "—"
    Surface(color = Raised, shape = RoundedCornerShape(18.dp), modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (start != null && interval != null) {
                val elapsed = (latest.sampledAtMs - start.sampledAtMs) / 1000
                Text("С отметки · $elapsed с", color = Ink, fontWeight = FontWeight.SemiBold)
            } else {
                Text("С начала работы VPN", color = Ink, fontWeight = FontWeight.SemiBold)
            }
            TextButton(onClick = {
                TunnelService.uploadMarker.value = if (start == null) TunnelService.upload.value else null
            }) {
                Text(if (start == null) "Отметить начало интервала" else "Показать всю сессию")
            }
            Metric("Заполнений очереди", stats.full.toString())
            Metric("Время с полной очередью", formatQueueTime(stats.fullUs))
            if (stats.currentFullUs > 0) {
                Metric("Очередь заполнена уже", formatQueueTime(stats.currentFullUs))
            }
            Metric("Сброшено при переполнении", stats.dropped.toString())
            Metric("Пакетов выдано из очереди", stats.dequeued.toString())
            Metric("Среднее ожидание в очереди", wait)
            Metric("Осталось при закрытии сессий", stats.leftOnClose.toString())
            HorizontalDivider(color = Muted.copy(alpha = .2f))
            if (stats.tcpSamples > 0) {
                Metric("Подтверждено до релея", String.format(java.util.Locale("ru"),
                    "%.2f МБ", stats.ackedBytes / 1e6))
                Metric("Повторных сегментов TCP", stats.retransmitted.toString())
            } else {
                Text("Пока нет данных внешнего TCP", color = Muted)
            }
            Text("Отметка берётся по последней выборке. Подтверждения TCP относятся к релею. Доставку файла показывает приложение отправителя.",
                color = Muted, style = MaterialTheme.typography.bodySmall)
        }
    }
}

@Composable
private fun Metric(name: String, value: String) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(name, Modifier.weight(1f), color = Muted, style = MaterialTheme.typography.bodyMedium)
        Spacer(Modifier.width(10.dp))
        Text(value, color = Ink, fontWeight = FontWeight.Medium)
    }
}

private fun formatQueueTime(us: Long): String = when {
    us == 0L -> "0 мс"
    us < 1_000L -> "< 1 мс"
    us < 1_000_000L -> "${us / 1000} мс"
    else -> String.format(java.util.Locale("ru"), "%.2f с", us / 1e6)
}

@Composable
private fun SplitRules(current: String, active: Boolean, save: (String) -> Unit, close: () -> Unit) {
    val context = LocalContext.current
    var text by remember { mutableStateOf(current) }
    val error = remember(text, context) {
        if (text.isBlank()) null else runCatching {
            Split.parse(text) { cc -> Split.hasCountry(context, cc) }
        }.exceptionOrNull()?.message
    }
    AlertDialog(
        onDismissRequest = close, title = { Text("Split-правила") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    "По одному правилу на строку: «direct geoip:ru» или «direct 203.0.113.0/24». " +
                        "Перечисленные адреса работают напрямую. DNS-серверы VPN остаются в туннеле." +
                        if (active) " Применится после отключения и нового запуска VPN." else "",
                    color = Muted, style = MaterialTheme.typography.bodyMedium
                )
                OutlinedTextField(
                    value = text, onValueChange = { text = it },
                    modifier = Modifier.fillMaxWidth().heightIn(min = 110.dp),
                    placeholder = { Text("direct geoip:ru") },
                    isError = error != null,
                    supportingText = error?.let { e -> { Text(e) } }
                )
            }
        },
        confirmButton = { TextButton(enabled = error == null, onClick = { save(text) }) { Text("Сохранить") } },
        dismissButton = { TextButton(close) { Text("Отмена") } }
    )
}

@Composable
private fun DirectApps(excluded: Set<String>, active: Boolean, save: (Set<String>) -> Unit, close: () -> Unit) {
    val context = LocalContext.current
    val apps = remember {
        val pm = context.packageManager
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val resolved = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            pm.queryIntentActivities(intent, PackageManager.ResolveInfoFlags.of(0))
        } else {
            @Suppress("DEPRECATION") pm.queryIntentActivities(intent, 0)
        }
        resolved.map { it.activityInfo.packageName to it.loadLabel(pm).toString() }
            .distinctBy { it.first }.sortedBy { it.second.lowercase() }
    }
    var chosen by remember { mutableStateOf(excluded) }
    AlertDialog(
        onDismissRequest = close, title = { Text("Обход VPN") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("Выбранные приложения всегда работают напрямую, без туннеля." +
                    if (active) " Применится после отключения и нового запуска VPN." else "",
                    color = Muted, style = MaterialTheme.typography.bodyMedium)
                LazyColumn(Modifier.heightIn(max = 380.dp)) {
                    items(apps.size) { i ->
                        val (pkg, label) = apps[i]
                        Row(
                            Modifier.fillMaxWidth().selectable(
                                pkg in chosen, true, Role.Checkbox
                            ) {
                                chosen = if (pkg in chosen) chosen - pkg else chosen + pkg
                            }.padding(vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Checkbox(pkg in chosen, null)
                            Column(Modifier.padding(start = 4.dp)) {
                                Text(label, fontWeight = FontWeight.Medium)
                                Text(pkg, color = Muted, style = MaterialTheme.typography.bodySmall)
                            }
                        }
                    }
                }
            }
        },
        confirmButton = {
            TextButton({
                Vault(context).exclude(chosen)
                save(chosen)
            }) { Text("Сохранить") }
        },
        dismissButton = { TextButton(close) { Text("Отмена") } }
    )
}

@Composable
private fun QrDialog(profile: Profile, close: () -> Unit) {
    val clipboard = LocalContext.current.getSystemService(ClipboardManager::class.java)
    val image = remember(profile) {
        val matrix = QRCodeWriter().encode(profile.link(), BarcodeFormat.QR_CODE, 512, 512,
            mapOf(EncodeHintType.MARGIN to 3))
        val pixels = IntArray(512 * 512) { if (matrix[it % 512, it / 512]) 0xff000000.toInt() else -1 }
        Bitmap.createBitmap(pixels, 512, 512, Bitmap.Config.ARGB_8888).asImageBitmap()
    }
    AlertDialog(
        properties = DialogProperties(securePolicy = SecureFlagPolicy.SecureOn),
        onDismissRequest = close, title = { Text("Ключ доступа") },
        text = { Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Image(image, "QR-код подключения", Modifier.fillMaxWidth().aspectRatio(1f))
            Text("Код содержит секретный ключ. Не публикуйте его и не передавайте посторонним.")
        } },
        confirmButton = { TextButton({
            val clip = ClipData.newPlainText("R-DPI", profile.link())
            clip.description.extras = PersistableBundle().apply {
                putBoolean("android.content.extra.IS_SENSITIVE", true)
            }
            clipboard.setPrimaryClip(clip)
            close()
        }) { Text("Копировать ключ") } },
        dismissButton = { TextButton(close) { Text("Закрыть") } }
    )
}
