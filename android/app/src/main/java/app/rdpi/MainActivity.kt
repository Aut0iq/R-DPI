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
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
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
private val Lime = Color(0xFFD3F971)

internal class Palette(
    val background: Color, val text: Color, val muted: Color, val outline: Color,
    val segmentTrack: Color, val segmentActive: Color, val messageBg: Color, val raised: Color,
    val primary: Color
)

private val LightPalette = Palette(
    background = Color(0xFFF4F5EF), text = Pine, muted = Color(0xFF52635E), outline = Color(0xFF8C9D95),
    segmentTrack = Color(0xFFE1E7DE), segmentActive = Color.White, messageBg = Color(0xFFE3EDDA),
    raised = Color.White, primary = Pine
)

private val DarkPalette = Palette(
    background = Color(0xFF101B17), text = Color(0xFFE3EDE8), muted = Color(0xFF7E968C), outline = Color(0xFF3D5249),
    segmentTrack = Color(0xFF1B2924), segmentActive = Color(0xFF33483F), messageBg = Color(0xFF20362D),
    raised = Color(0xFF1C2B26), primary = Color(0xFF2E7D64)
)

internal val LocalPalette = compositionLocalOf { LightPalette }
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

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val dark = isSystemInDarkTheme()
            val palette = if (dark) DarkPalette else LightPalette
            val base = if (dark) darkColorScheme() else lightColorScheme()
            MaterialTheme(colorScheme = base.copy(
                primary = palette.primary, onPrimary = Color.White,
                background = palette.background, surface = palette.raised,
                onSurface = palette.text, onBackground = palette.text, outline = palette.outline
            )) {
                CompositionLocalProvider(LocalPalette provides palette) { Home(model) }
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
    Box(Modifier.fillMaxSize().background(Paper).safeDrawingPadding().imePadding(), contentAlignment = Alignment.TopCenter) {
        Column(
            Modifier.widthIn(max = 540.dp).fillMaxWidth().verticalScroll(rememberScrollState()).padding(22.dp),
            verticalArrangement = Arrangement.spacedBy(18.dp)
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Image(painterResource(R.drawable.ic_rdpi), null, Modifier.size(42.dp).clip(RoundedCornerShape(13.dp)))
                Text("R-DPI", fontWeight = FontWeight.Black, fontSize = 29.sp, letterSpacing = (-1).sp, color = Ink)
                Spacer(Modifier.weight(1f))
                Text("VPN  /  " + BuildConfig.VERSION_NAME, fontFamily = FontFamily.Monospace, fontSize = 13.sp, color = Muted)
            }
            Segments(listOf("Подключиться", "Self-hosted"), model.tab, !busy) {
                model.tab = it
                sensitive = false
                model.message = ""
            }
            if (model.message.isNotEmpty()) {
                Text(model.message, color = Ink, modifier = Modifier.fillMaxWidth()
                    .background(MessageBg, RoundedCornerShape(14.dp)).padding(14.dp))
            }
            if (model.tab == 0) Connection(model, status) { sensitive = it }
            else SetupForm(model, status.active)
        }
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
private fun RouteCard(profile: Profile?, status: TunnelState) {
    Column(
        Modifier.fillMaxWidth().background(Pine, RoundedCornerShape(28.dp)).padding(22.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (status.active && status != TunnelState.UP)
                CircularProgressIndicator(Modifier.size(15.dp), color = Lime, strokeWidth = 2.dp)
            else Box(Modifier.size(10.dp).background(if (status == TunnelState.UP) Lime else Color(0xFFADC6BF), CircleShape))
            Spacer(Modifier.width(10.dp))
            Text(status.label, fontSize = 21.sp, color = Color.White, fontWeight = FontWeight.SemiBold)
        }
        Text(profile?.let { "${it.entry}:${it.port}" } ?: "Добавьте ключ или настройте сервер",
            color = Color(0xFFC0D7D0), fontSize = 14.sp)
        Box(Modifier.fillMaxWidth().height(84.dp)) {
            Canvas(Modifier.fillMaxSize()) {
                val w = size.width
                val h = size.height
                val line = Path().apply {
                    moveTo(18.dp.toPx(), h * .68f)
                    cubicTo(w * .29f, h * .68f, w * .3f, h * .26f, w * .5f, h * .26f)
                    cubicTo(w * .7f, h * .26f, w * .71f, h * .68f, w - 18.dp.toPx(), h * .68f)
                }
                drawPath(line, if (status == TunnelState.UP) Lime else Color(0xFF699287), style = Stroke(2.dp.toPx()))
                drawCircle(Lime.copy(alpha = .14f), 22.dp.toPx(), Offset(w * .5f, h * .26f))
            }
            listOf("C", "R", "X").forEachIndexed { i, code ->
                val at = listOf(Alignment.BottomStart, Alignment.TopCenter, Alignment.BottomEnd)[i]
                Box(Modifier.align(at).padding(vertical = if (i == 1) 4.dp else 9.dp).size(36.dp)
                    .background(if (i == 1) Lime else Color.White, CircleShape),
                    contentAlignment = Alignment.Center) {
                    Text(code, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, color = Pine)
                }
            }
        }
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
        if (it.resultCode == Activity.RESULT_OK) context.startForegroundService(service)
        else model.message = "Android не разрешил запуск VPN."
    }
    fun prepare() {
        val intent = VpnService.prepare(context)
        if (intent != null) permission.launch(intent) else context.startForegroundService(service)
    }
    val notifications = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { prepare() }
    fun connect() {
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) notifications.launch(Manifest.permission.POST_NOTIFICATIONS) else prepare()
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
    RouteCard(if (importing) candidate else saved, status)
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
            scanner.launch(ScanOptions().setCaptureActivity(QrActivity::class.java)
                .setDesiredBarcodeFormats(ScanOptions.QR_CODE).setBeepEnabled(false)
                .setBarcodeImageEnabled(false).setOrientationLocked(false)
                .setPrompt("Наведите камеру на QR-код R-DPI"))
        }, modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp), shape = RoundedCornerShape(16.dp)) {
            Text("Сканировать QR-код")
        }
    }
    Action(if (status.active) "Отключиться" else "Подключиться", !importing || candidate != null) {
        when {
            status.active -> context.startService(Intent(context, TunnelService::class.java).setAction(TunnelService.STOP))
            !importing -> connect()
            candidate != null && saved != null -> replace = candidate
            candidate != null -> save(candidate)
        }
    }
    if (!importing && saved != null) {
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
                    model.save(updated) {}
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
    if (saved != null) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            TextButton({ showQr = true }) { Text("Ключ и QR-код") }
            if (!status.active) TextButton({
                input = ""
                markSensitive(false)
                editing = !editing
            }) { Text(if (editing) "Отменить" else "Другой ключ") }
        }
        if (showQr) QrDialog(saved) { showQr = false }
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
        split = rules
        showSplit = false
    }) { showSplit = false }
    Text("IPv4 и DNS идут через VPN. Один ключ рассчитан на одно активное устройство.",
        color = Muted, style = MaterialTheme.typography.bodyMedium)
    replace?.let { profile ->
        AlertDialog(onDismissRequest = { replace = null }, title = { Text("Заменить профиль?") },
            text = { Text("Сохранённый ключ будет заменён ключом для ${profile.entry}.") },
            confirmButton = { TextButton({ replace = null; save(profile) }) { Text("Заменить") } },
            dismissButton = { TextButton({ replace = null }) { Text("Отмена") } })
    }
}

@Composable
private fun SplitRules(current: String, active: Boolean, save: (String) -> Unit, close: () -> Unit) {
    val context = LocalContext.current
    var text by remember { mutableStateOf(current) }
    val error = if (text.isBlank()) null else runCatching {
        Split.parse(text) { cc ->
            runCatching { context.assets.open("geoip/$cc-v4.zone").close() }.isSuccess
        }
    }.exceptionOrNull()?.message
    AlertDialog(
        onDismissRequest = close, title = { Text("Split-правила") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    "По одному правилу на строку: «direct geoip:ru» или «direct 203.0.113.0/24». " +
                        "Перечисленные адреса работают напрямую. DNS-серверы VPN остаются в туннеле." +
                        if (active) " Применится после переподключения." else "",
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
                    if (active) " Применится после переподключения." else "",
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
