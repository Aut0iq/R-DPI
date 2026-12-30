package app.rdpi

import android.app.Application
import android.os.Handler
import android.os.Looper
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class HostQuestion(val host: String, val fingerprint: String) {
    val answer = CompletableFuture<Boolean>()
}

class ClientModel(app: Application) : AndroidViewModel(app) {
    private val vault = Vault(app)
    private val main = Handler(Looper.getMainLooper())
    @Volatile private var closed = false
    // Owned by the Activity's retained ViewModel so rotation does not count as a new opening.
    var newOpening = true
    var externalDialog = false
    var tab by mutableIntStateOf(0)
    var profile by mutableStateOf<Profile?>(null)
        private set
    var message by mutableStateOf("")
    var progress by mutableStateOf<String?>(null)
        private set
    var question by mutableStateOf<HostQuestion?>(null)
        private set

    init {
        prepareCountries()
        viewModelScope.launch {
            try {
                profile = withContext(Dispatchers.IO) { vault.profile() }
            } catch (_: Exception) {
                message = "Не удалось прочитать профиль. Импортируйте ключ заново."
            }
        }
    }

    fun prepareCountries() {
        viewModelScope.launch(Dispatchers.IO) {
            try {
                Split.prepareCountries(getApplication(), vault.split())
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (_: Exception) {
                // Optional warm-up only. TunnelService reports a setup error
                // if loading the required routes still fails at connect time.
            }
        }
    }

    fun save(candidate: Profile, after: () -> Unit) {
        viewModelScope.launch {
            try {
                withContext(Dispatchers.IO) { vault.save(candidate) }
                profile = candidate
                message = ""
                after()
            } catch (_: Exception) {
                message = "Не удалось сохранить профиль или запустить VPN."
            }
        }
    }

    private fun verify(host: String, fingerprint: String): Boolean {
        val current = HostQuestion(host, fingerprint)
        main.post { if (closed) current.answer.complete(false) else question = current }
        return try {
            current.answer.get(90, TimeUnit.SECONDS)
        } catch (_: Exception) {
            false
        } finally {
            main.post { if (question === current) question = null }
        }
    }

    fun install(hosts: List<SshTarget>, token: String?, maskMode: Int = 0, cover: String = "") {
        if (progress != null) return
        message = ""
        progress = "Подготовка установки"
        viewModelScope.launch {
            try {
                val installer = Provisioner(getApplication(), vault, ::verify) { stage ->
                    if (closed) throw SetupError("Установка отменена.")
                    main.post { if (!closed) progress = stage }
                }
                profile = withContext(Dispatchers.IO) { installer.install(hosts, token, maskMode, cover) }
                tab = 0
                message = "Установка завершена. Ключ сохранён на этом устройстве."
            } catch (e: SetupError) {
                message = e.message ?: "Установка не завершена."
            } catch (_: Exception) {
                message = "Установка прервана. Проверьте доступ к VPS и повторите с теми же адресами."
            } finally {
                hosts.forEach { it.password.fill(0) }
                progress = null
            }
        }
    }

    override fun onCleared() {
        closed = true
        question?.answer?.complete(false)
        super.onCleared()
    }
}
