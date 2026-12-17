package app.rdpi

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp

private class ServerFields {
    var ip by mutableStateOf("")
    var port by mutableStateOf("22")
    var user by mutableStateOf("root")
    var password by mutableStateOf("")

    fun valid(): Boolean = runCatching {
        validateServer(ip.trim())
        require(port.toIntOrNull() in 1..65535)
        require(user.matches(Regex("[a-zA-Z_][a-zA-Z_0-9-]{0,31}")))
        require(password.isNotEmpty())
    }.isSuccess

    fun take(): SshTarget {
        val host = SshTarget(ip.trim(), port.toInt(), user, password.toByteArray())
        password = ""
        return host
    }
}

@Composable
private fun Field(
    label: String, value: String, modifier: Modifier = Modifier,
    type: KeyboardType = KeyboardType.Ascii, onEdit: (String) -> Unit
) {
    OutlinedTextField(
        value = value, onValueChange = onEdit,
        singleLine = true, modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(14.dp), label = { Text(label) },
        keyboardOptions = KeyboardOptions(keyboardType = type, autoCorrectEnabled = false),
        visualTransformation = if (type == KeyboardType.Password) PasswordVisualTransformation()
            else VisualTransformation.None
    )
}

@Composable
private fun Target(title: String, fields: ServerFields) {
    Surface(shape = RoundedCornerShape(22.dp), color = Raised) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Field("IPv4 сервера", fields.ip, Modifier.weight(1f)) { fields.ip = it.take(15) }
                Field("SSH-порт", fields.port, Modifier.width(105.dp), KeyboardType.Number) {
                    fields.port = it.take(5)
                }
            }
            Field("Пользователь SSH", fields.user) { fields.user = it.take(32) }
            Field("Пароль SSH", fields.password, type = KeyboardType.Password) { fields.password = it }
        }
    }
}

@Composable
fun SetupForm(model: ClientModel, active: Boolean) {
    var split by remember { mutableStateOf(false) }
    val entry = remember { ServerFields() }
    val exit = remember { ServerFields() }
    var online by remember { mutableStateOf(false) }
    var token by remember { mutableStateOf("") }
    var review by remember { mutableStateOf(false) }
    val progress = model.progress
    if (active) {
        Text("Перед установкой отключите текущее соединение R-DPI.")
        Action("К подключению") { model.tab = 0 }
        return
    }
    if (progress != null) {
        LinearProgressIndicator(Modifier.fillMaxWidth())
        Text(progress, fontWeight = FontWeight.SemiBold)
        Text("Не закрывайте приложение до окончания настройки.", color = Muted)
        return
    }
    Text("Ваши серверы", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
    Segments(listOf("Один VPS", "Два VPS"), if (split) 1 else 0, true) {
        split = it == 1
        if (!split) exit.password = ""
    }
    Text(if (split) "R пересылает трафик, X выпускает его в интернет. Укажите разные адреса."
        else "R и X работают на одном VPS. У этого сервера будут ключи обеих ролей.", color = Muted)
    Target(if (split) "R  /  Вход" else "R + X  /  Вход и выход", entry)
    if (split) Target("X  /  Выход", exit)
    Text("Debian или Ubuntu, x86-64, systemd. Нужен root или sudo без запроса пароля. Пароли SSH не сохраняются.",
        color = Muted, style = MaterialTheme.typography.bodyMedium)
    Row(verticalAlignment = Alignment.CenterVertically) {
        Checkbox(online, { online = it; if (!it) token = "" })
        Text("Загрузить установщик с GitHub", fontWeight = FontWeight.SemiBold)
    }
    if (online) {
        Field("Токен GitHub", token, type = KeyboardType.Password) { token = it }
        Text("Приватный Aut0iq/R-DPI: достаточно Contents: Read-only. Токен не сохраняется и не передаётся на VPS.",
            color = Muted, style = MaterialTheme.typography.bodyMedium)
    } else {
        Text("Будет использована копия установщика из APK. Доступ к GitHub не нужен.",
            color = Muted, style = MaterialTheme.typography.bodyMedium)
    }
    var maskMode by remember { mutableStateOf(0) }
    var cover by remember { mutableStateOf("www.microsoft.com") }
    Text("Маскировка TCP-транспорта", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
    Segments(listOf("Выкл", "Форма TLS", "TLS + зонды"), maskMode, true) { maskMode = it }
    if (maskMode > 0) {
        Field("Домен прикрытия", cover) { cover = it.lowercase().filter { c -> c.isLetterOrDigit() || c == '.' || c == '-' }.take(253) }
        Text(if (maskMode == 2) "Посторонние подключения будут проксироваться на этот сайт: активные зонды встретит настоящий TLS-сервер."
            else "Трафик примет форму TLS 1.3 к этому домену. Активные зонды маскировку вскрывают.", color = Muted, style = MaterialTheme.typography.bodyMedium)
    } else {
        Text("Текущее поведение: шумный TCP без формы.", color = Muted, style = MaterialTheme.typography.bodyMedium)
    }
    val coverValid = cover.count { it == '.' } >= 1 && cover.length >= 4 && !cover.startsWith('.') && !cover.endsWith('.')
    val different = !split || entry.ip.trim() != exit.ip.trim()
    if (!different && entry.ip.isNotBlank()) Text("Для одного адреса выберите «Один VPS».", color = MaterialTheme.colorScheme.error)
    Action("Проверить и установить", entry.valid() && (!split || exit.valid()) && different && (!online || token.isNotBlank()) && (maskMode == 0 || coverValid)) {
        review = true
    }
    if (review) {
        AlertDialog(
            onDismissRequest = { review = false }, title = { Text("Установить R-DPI?") },
            text = {
                Text(buildString {
                    append(if (split) "R: ${entry.ip}\nX: ${exit.ip}" else "R + X: ${entry.ip}")
                    append("\n\nНа VPS будут созданы службы systemd. На выходе включатся пересылка IPv4, TUN и NAT. При необходимости установятся iproute2 и nftables.")
                    append("\n\nРазрешите UDP 41001 и TCP 41001 на R")
                    if (maskMode > 0) append("\n\nМаскировка: TCP-транспорт примет форму TLS 1.3 к $cover" + if (maskMode == 2) ", зонды будут проксироваться на этот сайт." else ".")
                    if (split) append(" и UDP 41002 от R на X")
                    append(". Изменения выполняются с правами администратора.")
                    if (model.profile != null) append("\n\nПри успехе текущий профиль будет заменён. Сначала сохраните его ключ.")
                })
            },
            confirmButton = { TextButton({
                review = false
                val hosts = if (split) listOf(entry.take(), exit.take()) else listOf(entry.take())
                model.install(hosts, if (online) token.trim() else null, maskMode, cover.trim())
                token = ""
            }) { Text("Установить") } },
            dismissButton = { TextButton({ review = false }) { Text("Отмена") } }
        )
    }
}
