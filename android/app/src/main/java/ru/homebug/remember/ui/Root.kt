package ru.homebug.remember.ui

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.flow.MutableStateFlow
import ru.homebug.remember.ui.screens.BiometricScreen
import ru.homebug.remember.ui.screens.LoginScreen
import ru.homebug.remember.ui.screens.TwoFactorScreen
import ru.homebug.remember.ui.theme.Brass
import ru.homebug.remember.ui.theme.Graphite

@Composable
fun RememberRoot(
    vm: MainViewModel,
    activity: FragmentActivity,
    openReminders: MutableStateFlow<Boolean>,
) {
    val auth by vm.auth.collectAsStateWithLifecycle()
    val openRemindersFlag by openReminders.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    val context = LocalContext.current
    val notificationPermission = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { }

    LaunchedEffect(vm) {
        vm.messages.collect { message -> snackbar.showSnackbar(message) }
    }

    LaunchedEffect(auth.mode) {
        if (
            auth.mode == AuthMode.Authenticated &&
            Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS,
            ) != PackageManager.PERMISSION_GRANTED
        ) {
            notificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }

    Box(
        Modifier
            .fillMaxSize()
            .background(Graphite),
    ) {
        when (auth.mode) {
            AuthMode.Checking -> Box(
                Modifier.fillMaxSize(),
                contentAlignment = Alignment.Center,
            ) {
                CircularProgressIndicator(color = Brass)
            }

            AuthMode.Biometric -> BiometricScreen(vm, activity)
            AuthMode.Credentials -> LoginScreen(auth, vm::login)
            AuthMode.TwoFactor -> TwoFactorScreen(
                state = auth,
                onSubmit = vm::submitTwoFactor,
                onBack = vm::backToCredentials,
            )

            AuthMode.Authenticated -> MainScaffold(
                vm = vm,
                openReminders = openRemindersFlag,
                onOpenRemindersHandled = { openReminders.value = false },
            )
        }

        SnackbarHost(
            hostState = snackbar,
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .padding(16.dp),
        )
    }
}
