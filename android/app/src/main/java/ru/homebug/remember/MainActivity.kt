package ru.homebug.remember

import android.content.Intent
import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.compose.runtime.getValue
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import kotlinx.coroutines.flow.MutableStateFlow
import ru.homebug.remember.push.PushChannels
import ru.homebug.remember.ui.MainViewModel
import ru.homebug.remember.ui.RememberRoot
import ru.homebug.remember.ui.theme.RememberTheme

class MainActivity : FragmentActivity() {

    private val openReminders = MutableStateFlow(false)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        PushChannels.ensure(this)
        handleIntent(intent)
        setContent {
            val viewModel: MainViewModel = viewModel()
            val data by viewModel.data.collectAsStateWithLifecycle()
            RememberTheme(theme = data.profile?.theme) {
                RememberRoot(
                    vm = viewModel,
                    activity = this,
                    openReminders = openReminders,
                )
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent)
    }

    private fun handleIntent(intent: Intent?) {
        if (intent == null) return

        val hasExtra = intent.getBooleanExtra(EXTRA_OPEN_REMINDERS, false)
        val hasAction = intent.action == ACTION_OPEN_REMINDERS
        val isReminder = intent.getStringExtra(EXTRA_TYPE) == TYPE_REMINDER

        if (hasExtra || hasAction || isReminder) {
            openReminders.value = true
        }

        intent.removeExtra(EXTRA_OPEN_REMINDERS)
        intent.removeExtra(EXTRA_TYPE)
        if (hasAction) intent.action = null
    }

    companion object {
        const val EXTRA_OPEN_REMINDERS = "open_reminders"
        const val ACTION_OPEN_REMINDERS = "OPEN_REMINDERS"
        const val EXTRA_TYPE = "type"
        const val TYPE_REMINDER = "reminder"
    }
}
