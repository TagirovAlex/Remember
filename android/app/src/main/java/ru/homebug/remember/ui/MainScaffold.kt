package ru.homebug.remember.ui

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.activity.compose.BackHandler
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Autorenew
import androidx.compose.material.icons.outlined.Dashboard
import androidx.compose.material.icons.outlined.Dns
import androidx.compose.material.icons.outlined.MoreHoriz
import androidx.compose.material.icons.outlined.NotificationsNone
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import ru.homebug.remember.ui.screens.DashboardScreen
import ru.homebug.remember.ui.screens.DevicesScreen
import ru.homebug.remember.ui.screens.ExpenseFormScreen
import ru.homebug.remember.ui.screens.ExpensesScreen
import ru.homebug.remember.ui.screens.MoreScreen
import ru.homebug.remember.ui.screens.NotificationsScreen
import ru.homebug.remember.ui.screens.PaymentsScreen
import ru.homebug.remember.ui.screens.ReminderArchiveScreen
import ru.homebug.remember.ui.screens.ReminderFormScreen
import ru.homebug.remember.ui.screens.RemindersScreen
import ru.homebug.remember.ui.screens.ServerFormScreen
import ru.homebug.remember.ui.screens.ServersScreen
import ru.homebug.remember.ui.screens.SubscriptionFormScreen
import ru.homebug.remember.ui.screens.SubscriptionsScreen
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Graphite
import ru.homebug.remember.ui.theme.GraphiteElevated
import ru.homebug.remember.ui.theme.Muted

private enum class Tab(val label: String, val icon: ImageVector) {
    Overview("Обзор", Icons.Outlined.Dashboard),
    Servers("Серверы", Icons.Outlined.Dns),
    Subscriptions("Подписки", Icons.Outlined.Autorenew),
    Reminders("Напоминания", Icons.Outlined.NotificationsNone),
    More("Ещё", Icons.Outlined.MoreHoriz),
}

private object Route {
    const val ServerForm = "server_form"
    const val SubscriptionForm = "subscription_form"
    const val ExpenseForm = "expense_form"
    const val Expenses = "expenses"
    const val Devices = "devices"
    const val Payments = "payments"
    const val Notifications = "notifications"
    const val ReminderForm = "reminder_form"
    const val ReminderArchive = "reminder_archive"
}

@Composable
fun MainScaffold(
    vm: MainViewModel,
    openReminders: Boolean = false,
    onOpenRemindersHandled: () -> Unit = {},
) {
    val data by vm.data.collectAsStateWithLifecycle()
    val update by vm.update.collectAsStateWithLifecycle()
    val admin by vm.admin.collectAsStateWithLifecycle()
    var tabName by rememberSaveable { mutableStateOf(Tab.Overview.name) }
    var route by rememberSaveable { mutableStateOf<String?>(null) }
    var editingReminderId by rememberSaveable { mutableStateOf<Int?>(null) }
    var copyingReminderId by rememberSaveable { mutableStateOf<Int?>(null) }
    val tab = runCatching { Tab.valueOf(tabName) }.getOrDefault(Tab.Overview)

    LaunchedEffect(openReminders) {
        if (openReminders) {
            tabName = Tab.Reminders.name
            route = null
            editingReminderId = null
            copyingReminderId = null
            onOpenRemindersHandled()
        }
    }

    BackHandler(enabled = route != null) {
        when {
            route == Route.ExpenseForm -> route = Route.Expenses
            route == Route.ReminderForm && copyingReminderId != null -> {
                copyingReminderId = null
                route = Route.ReminderArchive
            }
            else -> {
                route = null
                editingReminderId = null
                copyingReminderId = null
            }
        }
    }

    when (route) {
        Route.ServerForm -> ServerFormScreen(
            onBack = { route = null },
            onSave = { payload -> vm.createServer(payload) { route = null } },
        )

        Route.SubscriptionForm -> SubscriptionFormScreen(
            onBack = { route = null },
            onSave = { payload -> vm.createSubscription(payload) { route = null } },
        )

        Route.ExpenseForm -> ExpenseFormScreen(
            onBack = { route = Route.Expenses },
            onSave = { payload ->
                vm.createExpense(payload) { route = Route.Expenses }
            },
        )

        Route.Expenses -> ExpensesScreen(
            data = data,
            refreshing = data.expensesRefreshing,
            onBack = { route = null },
            onRefresh = vm::refreshExpenses,
            onAdd = { route = Route.ExpenseForm },
            onDelete = vm::deleteExpense,
        )

        Route.Devices -> DevicesScreen(
            data = data,
            onBack = { route = null },
            onRefresh = vm::refresh,
            onRevoke = vm::revokeDevice,
            onSetPush = vm::setPushEnabled,
        )

        Route.Payments -> PaymentsScreen(
            data = data,
            refreshing = data.paymentsRefreshing,
            onBack = { route = null },
            onRefresh = vm::refreshPayments,
        )

        Route.Notifications -> NotificationsScreen(
            data = data,
            refreshing = data.notificationsRefreshing,
            onBack = { route = null },
            onRefresh = vm::refreshNotifications,
            onClear = vm::clearNotifications,
        )

        Route.ReminderArchive -> ReminderArchiveScreen(
            data = data,
            refreshing = data.archivedRemindersRefreshing,
            onBack = { route = null },
            onRefresh = vm::refreshArchivedReminders,
            onCopy = { id ->
                copyingReminderId = id
                editingReminderId = null
                route = Route.ReminderForm
            },
            onDelete = vm::deleteReminder,
        )

        Route.ReminderForm -> {
            val reminder = editingReminderId?.let { id ->
                data.reminders.firstOrNull { it.id == id }
            }
            val copySource = copyingReminderId?.let { id ->
                data.archivedReminders.firstOrNull { it.id == id }
            }
            if (editingReminderId != null && reminder == null) {
                LaunchedEffect(Unit) {
                    editingReminderId = null
                    route = null
                }
            } else if (copyingReminderId != null && copySource == null) {
                LaunchedEffect(Unit) {
                    copyingReminderId = null
                    route = Route.ReminderArchive
                }
            } else {
                ReminderFormScreen(
                    reminder = if (copySource == null) reminder else null,
                    copyFrom = copySource,
                    onBack = {
                        if (copySource != null) {
                            copyingReminderId = null
                            route = Route.ReminderArchive
                        } else {
                            editingReminderId = null
                            route = null
                        }
                    },
                    onSave = { payload ->
                        when {
                            copySource != null -> vm.createReminder(payload) {
                                copyingReminderId = null
                                editingReminderId = null
                                tabName = Tab.Reminders.name
                                route = null
                            }
                            reminder != null -> vm.updateReminder(reminder.id, payload) {
                                editingReminderId = null
                                route = null
                            }
                            else -> vm.createReminder(payload) {
                                editingReminderId = null
                                route = null
                            }
                        }
                    },
                )
            }
        }

        else -> Scaffold(
            containerColor = Graphite,
            bottomBar = {
                NavigationBar(
                    containerColor = GraphiteElevated,
                    tonalElevation = 0.0.dp,
                ) {
                    Tab.entries.forEach { item ->
                        NavigationBarItem(
                            selected = tab == item,
                            onClick = {
                                tabName = item.name
                                route = null
                            },
                            icon = {
                                Icon(
                                    imageVector = item.icon,
                                    contentDescription = item.label,
                                )
                            },
                            label = {
                                Text(
                                    text = item.label,
                                    style = MaterialTheme.typography.bodySmall,
                                    maxLines = 1,
                                )
                            },
                            colors = NavigationBarItemDefaults.colors(
                                selectedIconColor = Brass,
                                selectedTextColor = Brass,
                                indicatorColor = Brass.copy(alpha = 0.16f),
                                unselectedIconColor = Muted,
                                unselectedTextColor = Muted,
                            ),
                        )
                    }
                }
            },
        ) { padding ->
            Box(
                Modifier
                    .fillMaxSize()
                    .padding(padding),
            ) {
                when (tab) {
                    Tab.Overview -> DashboardScreen(
                        data = data,
                        refreshing = data.dashboardRefreshing,
                        onRefresh = vm::refreshDashboard,
                        onPayServer = vm::payServer,
                        onPaySubscription = vm::paySubscription,
                    )

                    Tab.Servers -> ServersScreen(
                        data = data,
                        refreshing = data.serversRefreshing,
                        onRefresh = vm::refreshServers,
                        onPay = vm::payServer,
                        onToggle = vm::setServerActive,
                        onAdd = { route = Route.ServerForm },
                    )

                    Tab.Subscriptions -> SubscriptionsScreen(
                        data = data,
                        refreshing = data.subscriptionsRefreshing,
                        onRefresh = vm::refreshSubscriptions,
                        onPay = vm::paySubscription,
                        onAdd = { route = Route.SubscriptionForm },
                    )

                    Tab.Reminders -> RemindersScreen(
                        data = data,
                        refreshing = data.remindersRefreshing,
                        onRefresh = vm::refreshReminders,
                        onToggle = vm::toggleReminder,
                        onEdit = { id ->
                            copyingReminderId = null
                            editingReminderId = id
                            route = Route.ReminderForm
                        },
                        onAdd = {
                            editingReminderId = null
                            copyingReminderId = null
                            route = Route.ReminderForm
                        },
                        onDelete = vm::deleteReminder,
                        onOpenArchive = {
                            route = Route.ReminderArchive
                            vm.refreshArchivedReminders()
                        },
                    )

                    Tab.More -> MoreScreen(
                        data = data,
                        admin = admin,
                        onOpenExpenses = { route = Route.Expenses },
                        onOpenNotifications = { route = Route.Notifications },
                        onOpenDevices = { route = Route.Devices },
                        onOpenPayments = { route = Route.Payments },
                        onCheckUpdates = { vm.checkForUpdates(force = true) },
                        onLoadAdmin = vm::loadAdmin,
                        onStartBot = vm::startBot,
                        onStopBot = vm::stopBot,
                        onSaveAdminSettings = vm::saveAdminSettings,
                        onSetTheme = vm::setTheme,
                        onRefresh = vm::refresh,
                        onLogout = vm::logout,
                    )
                }
            }
        }
    }

    UpdateDialog(
        state = update,
        onUpdate = vm::downloadAndInstallUpdate,
        onDismiss = vm::dismissUpdate,
    )
}
