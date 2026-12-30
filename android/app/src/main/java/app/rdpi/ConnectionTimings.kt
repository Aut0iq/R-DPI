package app.rdpi

internal enum class FailureStage(val code: String, val label: String) {
    SOCKET("socket", "Открытие сокета"),
    HANDSHAKE("handshake", "Ожидание READY"),
    SESSION("session", "Активная сессия"),
}

internal data class AttemptFailure(
    val number: Int,
    val stage: FailureStage,
    val elapsedMs: Long,
    val result: Int,
) {
    // The JNI result describes the local outcome only. Neither a timeout
    // nor a session end identifies a faulty host or physical network.
    val label: String get() = when (result) {
        1 -> "Истекло время ожидания"
        2 -> "Сессия завершена"
        else -> "Ошибка ввода-вывода"
    }
}

/** One local snapshot per TUN. All durations use SystemClock.elapsedRealtime(). */
internal data class ConnectionTimings(
    val workerMs: Long,
    val profileMs: Long,
    val builderMs: Long,
    val loadRulesMs: Long,
    val applyRulesMs: Long,
    val excludedRoutes: Int,
    val addressWaitMs: Long,
    val establishMs: Long,
    val defaultVpnMs: Long? = null,
    val firstReadyMs: Long? = null,
    val firstReadyAttempt: Int? = null,
    val socketMs: Long? = null,
    val handshakeMs: Long? = null,
    val latestReadyAttempt: Int? = null,
    val lastFailure: AttemptFailure? = null,
    val handovers: Int = 0,
    val manualRestarts: Int = 0,
) {
    fun ready(attempt: Int, elapsed: Long, socket: Long, handshake: Long) = copy(
        firstReadyMs = firstReadyMs ?: elapsed,
        firstReadyAttempt = firstReadyAttempt ?: attempt,
        socketMs = socket,
        handshakeMs = handshake,
        latestReadyAttempt = attempt,
    )
}
