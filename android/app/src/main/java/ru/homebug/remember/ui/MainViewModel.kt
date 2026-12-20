package ru.homebug.remember.ui

import android.app.Application
import android.os.Build
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.JsonElement
import ru.homebug.remember.data.AppGraph
import ru.homebug.remember.data.Dashboard
import ru.homebug.remember.data.Device
import ru.homebug.remember.data.Expense
import ru.homebug.remember.data.ExpenseCreate
import ru.homebug.remember.data.Payment
import ru.homebug.remember.data.Profile
import ru.homebug.remember.data.Reminder
import ru.homebug.remember.data.ReminderPatch
import ru.homebug.remember.data.Repository
import ru.homebug.remember.data.Server
import ru.homebug.remember.data.ServerCreate
import ru.homebug.remember.data.SessionExpiredException
import ru.homebug.remember.data.Subscription
import ru.homebug.remember.data.SubscriptionCreate
import ru.homebug.remember.data.update.InstallResult
import ru.homebug.remember.data.userMessage
import ru.homebug.remember.push.ArchivedNotification
import ru.homebug.remember.push.NotificationArchive
import ru.homebug.remember.push.PushRegistrar

enum class AuthMode { Checking, Biometric, Credentials, TwoFactor, Authenticated }

data class AuthState(
    val mode: AuthMode = AuthMode.Checking,
    val username: String = "",
    val challenge: String? = null,
    val pendingUsername: String = "",
    val busy: Boolean = false,
    val error: String? = null,
)

data class AppData(
    val dashboard: Dashboard? = null,
    val servers: List<Server> = emptyList(),
    val subscriptions: List<Subscription> = emptyList(),
    val reminders: List<Reminder> = emptyList(),
    val archivedReminders: List<Reminder> = emptyList(),
    val expenses: List<Expense> = emptyList(),
    val payments: List<Payment> = emptyList(),
    val devices: List<Device> = emptyList(),
    val notifications: List<ArchivedNotification> = emptyList(),
    val profile: Profile? = null,
    val loading: Boolean = false,
    val dashboardRefreshing: Boolean = false,
    val serversRefreshing: Boolean = false,
    val subscriptionsRefreshing: Boolean = false,
    val remindersRefreshing: Boolean = false,
    val archivedRemindersRefreshing: Boolean = false,
    val expensesRefreshing: Boolean = false,
    val paymentsRefreshing: Boolean = false,
    val notificationsRefreshing: Boolean = false,
)

/** Holds authentication state and the shared data snapshot for all screens. */
class MainViewModel(application: Application) : AndroidViewModel(application) {

    private val repository: Repository = AppGraph.repository(application)
    private val updateChecker = AppGraph.updateChecker(application)
    private val updateRepository = AppGraph.updateRepository(application)

    private val _auth = MutableStateFlow(AuthState())
    val auth = _auth.asStateFlow()

    private val _data = MutableStateFlow(AppData())
    val data = _data.asStateFlow()

    private val _update = MutableStateFlow(UpdateUiState())
    val update = _update.asStateFlow()

    private val _admin = MutableStateFlow(AdminState())
    val admin = _admin.asStateFlow()

    private val messageChannel = Channel<String>(Channel.BUFFERED)
    val messages = messageChannel.receiveAsFlow()

    private val notificationsMutex = Mutex()

    init {
        viewModelScope.launch {
            NotificationArchive.revision.collect { _ ->
                if (_auth.value.mode != AuthMode.Authenticated) return@collect
                try {
                    reloadNotifications()
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (_: Exception) {
                    Unit
                }
            }
        }
        viewModelScope.launch {
            repository.session.load()
            bootstrap()
            viewModelScope.launch {
                runCatching { PushRegistrar.cacheToken(repository.session) }
            }
        }
    }

    private fun bootstrap() {
        val username = repository.session.username.orEmpty()
        _auth.value = AuthState(
            mode = if (repository.session.hasDeviceToken()) {
                AuthMode.Biometric
            } else {
                AuthMode.Credentials
            },
            username = username,
        )
    }

    // --- Authentication ---------------------------------------------------

    fun login(username: String, password: String) {
        val name = username.trim()
        if (name.isBlank() || password.isBlank()) {
            _auth.update { it.copy(error = "Введите логин и пароль") }
            return
        }
        if (_auth.value.busy) return

        _auth.update { it.copy(busy = true, error = null) }
        viewModelScope.launch {
            try {
                val response = repository.login(name, password, deviceName())
                when {
                    response.status == "2fa_required" && response.challenge != null ->
                        _auth.update {
                            it.copy(
                                mode = AuthMode.TwoFactor,
                                challenge = response.challenge,
                                pendingUsername = name,
                                username = name,
                                busy = false,
                                error = null,
                            )
                        }

                    response.accessToken != null -> {
                        _auth.update { it.copy(username = name, busy = false, error = null) }
                        enterAuthenticated()
                    }

                    else -> _auth.update {
                        it.copy(busy = false, error = "Неожиданный ответ сервера")
                    }
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                _auth.update { it.copy(busy = false, error = error.userMessage()) }
            }
        }
    }

    fun submitTwoFactor(code: String) {
        val state = _auth.value
        val challenge = state.challenge
        if (challenge == null) {
            backToCredentials()
            return
        }
        if (code.length != 6) {
            _auth.update { it.copy(error = "Введите 6-значный код") }
            return
        }
        if (state.busy) return

        _auth.update { it.copy(busy = true, error = null) }
        viewModelScope.launch {
            try {
                val response = repository.loginTwoFactor(
                    challenge = challenge,
                    code = code,
                    deviceName = deviceName(),
                    username = state.pendingUsername.ifBlank { state.username },
                )
                if (response.accessToken == null) {
                    _auth.update {
                        it.copy(busy = false, error = "Неожиданный ответ сервера")
                    }
                    return@launch
                }
                _auth.update { it.copy(busy = false, error = null) }
                enterAuthenticated()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                _auth.update { it.copy(busy = false, error = error.userMessage()) }
            }
        }
    }

    fun backToCredentials() {
        _auth.update {
            it.copy(
                mode = AuthMode.Credentials,
                challenge = null,
                pendingUsername = "",
                busy = false,
                error = null,
            )
        }
    }

    /** Called after the biometric prompt succeeds; opens the remembered session. */
    fun biometricSucceeded() {
        viewModelScope.launch {
            _auth.update { it.copy(busy = true, error = null) }
            try {
                repository.refreshDeviceSession()
                enterAuthenticated()
            } catch (error: SessionExpiredException) {
                repository.session.clearTokens()
                runCatching { NotificationArchive.clear(getApplication()) }
                _data.value = AppData()
                _update.value = UpdateUiState()
                _admin.value = AdminState()
                _auth.value = AuthState(
                    mode = AuthMode.Credentials,
                    username = repository.session.username.orEmpty(),
                    error = "Сессия истекла. Войдите снова",
                )
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                runCatching { NotificationArchive.clear(getApplication()) }
                _data.value = AppData()
                _update.value = UpdateUiState()
                _admin.value = AdminState()
                _auth.value = AuthState(
                    mode = AuthMode.Credentials,
                    username = repository.session.username.orEmpty(),
                    error = error.userMessage(),
                )
            }
        }
    }

    /** Called when biometrics are missing or the prompt was cancelled. */
    fun biometricUnavailable(message: String? = null) {
        _auth.update {
            it.copy(mode = AuthMode.Credentials, busy = false, error = message)
        }
    }

    fun logout() {
        PushRegistrar.suppress()
        viewModelScope.launch {
            val deviceId = repository.session.deviceId
            if (deviceId != null) {
                runCatching { repository.deletePush(deviceId) }
                runCatching { repository.revokeDevice(deviceId) }
            }
            runCatching { NotificationArchive.clear(getApplication()) }
            repository.session.clearAll()
            _auth.value = AuthState(mode = AuthMode.Credentials)
            _data.value = AppData()
            _update.value = UpdateUiState()
            _admin.value = AdminState()
        }
    }

    private suspend fun enterAuthenticated() {
        PushRegistrar.onLogin()
        _auth.update {
            it.copy(
                mode = AuthMode.Authenticated,
                busy = false,
                error = null,
                challenge = null,
            )
        }
        _data.value = AppData()
        runCatching { PushRegistrar.register(repository) }
        loadAllInternal()
        checkForUpdates()
    }

    // --- Data -------------------------------------------------------------

    fun refresh() {
        viewModelScope.launch {
            runCatching { PushRegistrar.register(repository) }
            loadAllInternal()
        }
    }

    fun refreshDashboard() = refreshPart(
        start = { it.copy(dashboardRefreshing = true) },
        finish = { it.copy(dashboardRefreshing = false) },
    ) {
        val dashboard = repository.dashboard()
        _data.update { it.copy(dashboard = dashboard) }
    }

    fun refreshServers() = refreshPart(
        start = { it.copy(serversRefreshing = true) },
        finish = { it.copy(serversRefreshing = false) },
    ) {
        val servers = repository.servers()
        _data.update { it.copy(servers = servers) }
    }

    fun refreshSubscriptions() = refreshPart(
        start = { it.copy(subscriptionsRefreshing = true) },
        finish = { it.copy(subscriptionsRefreshing = false) },
    ) {
        val subscriptions = repository.subscriptions()
        _data.update { it.copy(subscriptions = subscriptions) }
    }

    fun refreshReminders() = refreshPart(
        start = { it.copy(remindersRefreshing = true) },
        finish = { it.copy(remindersRefreshing = false) },
    ) {
        val reminders = repository.reminders()
        _data.update { it.copy(reminders = reminders) }
    }

    fun refreshArchivedReminders() = refreshPart(
        start = { it.copy(archivedRemindersRefreshing = true) },
        finish = { it.copy(archivedRemindersRefreshing = false) },
    ) {
        val archived = repository.archivedReminders()
        _data.update { it.copy(archivedReminders = archived) }
    }

    fun refreshExpenses() = refreshPart(
        start = { it.copy(expensesRefreshing = true) },
        finish = { it.copy(expensesRefreshing = false) },
    ) {
        val expenses = repository.expenses()
        _data.update { it.copy(expenses = expenses) }
    }

    fun refreshPayments() = refreshPart(
        start = { it.copy(paymentsRefreshing = true) },
        finish = { it.copy(paymentsRefreshing = false) },
    ) {
        val payments = repository.payments()
        _data.update { it.copy(payments = payments) }
    }

    fun refreshNotifications() = refreshPart(
        start = { it.copy(notificationsRefreshing = true) },
        finish = { it.copy(notificationsRefreshing = false) },
    ) {
        reloadNotifications()
    }

    fun clearNotifications() {
        viewModelScope.launch {
            try {
                notificationsMutex.withLock {
                    NotificationArchive.clear(getApplication())
                    _data.update { it.copy(notifications = emptyList()) }
                }
                messageChannel.send("Архив уведомлений очищен")
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                messageChannel.send(error.message ?: "Не удалось очистить архив уведомлений")
            }
        }
    }

    private suspend fun reloadNotifications() {
        notificationsMutex.withLock {
            if (_auth.value.mode != AuthMode.Authenticated) return
            val notifications = NotificationArchive.list(getApplication())
            if (_auth.value.mode != AuthMode.Authenticated) return
            _data.update { it.copy(notifications = notifications) }
        }
    }

    private fun refreshPart(
        start: (AppData) -> AppData,
        finish: (AppData) -> AppData,
        block: suspend () -> Unit,
    ) {
        viewModelScope.launch {
            _data.update(start)
            try {
                block()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: SessionExpiredException) {
                forceLogout()
            } catch (error: Exception) {
                messageChannel.send(error.userMessage())
            } finally {
                _data.update(finish)
            }
        }
    }

    // --- Theme and admin --------------------------------------------------

    fun setTheme(theme: String) {
        val previous = _data.value.profile?.theme
        _data.update { data ->
            data.copy(profile = data.profile?.copy(theme = theme))
        }
        viewModelScope.launch {
            try {
                repository.setTheme(theme)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: SessionExpiredException) {
                forceLogout()
            } catch (error: Exception) {
                _data.update { data ->
                    val profile = data.profile
                    if (profile == null) data else data.copy(profile = profile.copy(theme = previous))
                }
                messageChannel.send(error.userMessage())
            }
        }
    }

    fun loadAdmin() {
        viewModelScope.launch { loadAdminInternal() }
    }

    private suspend fun loadAdminInternal() {
        _admin.update { it.copy(loading = true, error = null) }
        try {
            coroutineScope {
                val status = async { repository.adminStatus() }
                val settings = async { repository.adminSettings() }
                _admin.value = AdminState(
                    status = status.await(),
                    settings = settings.await(),
                )
            }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (error: SessionExpiredException) {
            forceLogout()
        } catch (error: Exception) {
            _admin.update { it.copy(loading = false, error = error.userMessage()) }
        }
    }

    fun startBot() = adminAction("Бот запущен") { repository.startBot() }

    fun stopBot() = adminAction("Бот остановлен") { repository.stopBot() }

    fun saveAdminSettings(values: Map<String, JsonElement>) = adminAction("Настройки сохранены") {
        repository.saveAdminSettings(values)
    }

    private fun adminAction(message: String, block: suspend () -> Unit) {
        viewModelScope.launch {
            _admin.update { it.copy(saving = true, error = null) }
            try {
                block()
                messageChannel.send(message)
                loadAdminInternal()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: SessionExpiredException) {
                forceLogout()
            } catch (error: Exception) {
                _admin.update { it.copy(saving = false, error = error.userMessage()) }
            }
        }
    }

    // --- Updates ----------------------------------------------------------

    fun checkForUpdates(force: Boolean = false) {
        viewModelScope.launch {
            val manifest = runCatching { updateChecker.check(force = force) }.getOrNull()
            if (_auth.value.mode != AuthMode.Authenticated) return@launch
            if (manifest == null) {
                if (force) messageChannel.send("Обновлений нет")
                return@launch
            }
            _update.value = UpdateUiState(manifest = manifest)
            runCatching { updateChecker.markShown() }
        }
    }

    fun dismissUpdate() {
        if (_update.value.manifest?.mandatory == true) return
        _update.value = UpdateUiState()
    }

    fun downloadAndInstallUpdate() {
        val manifest = _update.value.manifest ?: return
        if (_update.value.downloading) return

        viewModelScope.launch {
            _update.update { it.copy(downloading = true, progress = 0f, error = null) }
            try {
                val existing = _update.value.file
                val file = if (existing != null && updateRepository.verify(existing, manifest.sha256)) {
                    existing
                } else {
                    updateRepository.download(manifest) { progress ->
                        _update.update { it.copy(progress = progress) }
                    }
                }
                _update.update { it.copy(downloading = false, progress = 1f, file = file) }

                when (updateRepository.install(file)) {
                    InstallResult.Started -> Unit
                    InstallResult.NeedsPermission -> _update.update {
                        it.copy(
                            error = "Разрешите установку из неизвестных источников " +
                                "и нажмите «Установить» ещё раз",
                        )
                    }
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                _update.update {
                    it.copy(
                        downloading = false,
                        error = error.message ?: "Не удалось загрузить обновление",
                        file = null,
                    )
                }
            }
        }
    }

    private suspend fun loadAllInternal() {
        _data.update { it.copy(loading = true) }
        try {
            coroutineScope {
                val dashboard = async { repository.dashboard() }
                val servers = async { repository.servers() }
                val subscriptions = async { repository.subscriptions() }
                val reminders = async { repository.reminders() }
                val archivedReminders = async { repository.archivedReminders() }
                val expenses = async { repository.expenses() }
                val payments = async { repository.payments() }
                val devices = async { repository.devices() }
                val profile = async { repository.me() }

                _data.value = AppData(
                    dashboard = dashboard.await(),
                    servers = servers.await(),
                    subscriptions = subscriptions.await(),
                    reminders = reminders.await(),
                    archivedReminders = archivedReminders.await(),
                    expenses = expenses.await(),
                    payments = payments.await(),
                    devices = devices.await(),
                    profile = profile.await(),
                    loading = false,
                )
                try {
                    reloadNotifications()
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (_: Exception) {
                    Unit
                }
            }
        } catch (error: SessionExpiredException) {
            forceLogout()
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            _data.update { it.copy(loading = false) }
            messageChannel.send(error.userMessage())
        }
    }

    fun payServer(id: Int) = runAction {
        val result = repository.payServer(id)
        messageChannel.send(if (result.already) "Платёж уже отмечен сегодня" else "Платёж отмечен")
    }

    fun paySubscription(id: Int) = runAction {
        val result = repository.paySubscription(id)
        messageChannel.send(if (result.already) "Платёж уже отмечен сегодня" else "Платёж отмечен")
    }

    fun setServerActive(id: Int, active: Boolean) = runAction {
        repository.setServerActive(id, active)
    }

    fun createServer(payload: ServerCreate, onSuccess: () -> Unit) = runAction {
        repository.createServer(payload)
        messageChannel.send("Сервер добавлен")
        onSuccess()
    }

    fun createSubscription(payload: SubscriptionCreate, onSuccess: () -> Unit) = runAction {
        repository.createSubscription(payload)
        messageChannel.send("Подписка добавлена")
        onSuccess()
    }

    fun toggleReminder(id: Int) = runAction {
        repository.toggleReminder(id)
        messageChannel.send("Напоминание обновлено")
    }

    fun createReminder(payload: ReminderPatch, onSuccess: () -> Unit) = runAction {
        repository.createReminder(payload)
        messageChannel.send("Напоминание создано")
        onSuccess()
    }

    fun updateReminder(id: Int, payload: ReminderPatch, onSuccess: () -> Unit) = runAction {
        repository.updateReminder(id, payload)
        messageChannel.send("Напоминание обновлено")
        onSuccess()
    }

    fun deleteReminder(id: Int) = runAction {
        repository.deleteReminder(id)
        messageChannel.send("Напоминание удалено")
    }

    fun createExpense(payload: ExpenseCreate, onSuccess: () -> Unit) = runAction {
        repository.createExpense(payload)
        messageChannel.send("Расход добавлен")
        onSuccess()
    }

    fun deleteExpense(id: Int) = runAction {
        repository.deleteExpense(id)
        messageChannel.send("Расход удалён")
    }

    fun revokeDevice(id: Int) = runAction {
        repository.revokeDevice(id)
        messageChannel.send("Устройство отозвано")
    }

    fun setPushEnabled(id: Int, enabled: Boolean) = runAction {
        repository.setPushEnabled(id, enabled)
        messageChannel.send(
            if (enabled) "Push-уведомления включены" else "Push-уведомления выключены",
        )
    }

    private fun runAction(block: suspend () -> Unit) {
        viewModelScope.launch {
            try {
                block()
                loadAllInternal()
            } catch (error: SessionExpiredException) {
                forceLogout()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                messageChannel.send(error.userMessage())
            }
        }
    }

    private suspend fun forceLogout() {
        repository.session.clearTokens()
        runCatching { NotificationArchive.clear(getApplication()) }
        _auth.value = AuthState(
            mode = AuthMode.Credentials,
            username = repository.session.username.orEmpty(),
            error = "Сессия истекла. Войдите снова",
        )
        _data.value = AppData()
        _update.value = UpdateUiState()
        _admin.value = AdminState()
    }

    private fun deviceName(): String {
        val manufacturer = Build.MANUFACTURER.orEmpty().trim()
        val model = Build.MODEL.orEmpty().trim()
        return listOf(manufacturer, model)
            .filter { it.isNotBlank() }
            .joinToString(" ")
            .ifBlank { "Android" }
            .take(100)
    }
}
