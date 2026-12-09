package ru.homebug.remember

import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.viewmodel.compose.viewModel
import ru.homebug.remember.ui.MainViewModel
import ru.homebug.remember.ui.RememberRoot
import ru.homebug.remember.ui.theme.RememberTheme

class MainActivity : FragmentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            RememberTheme {
                val viewModel: MainViewModel = viewModel()
                RememberRoot(vm = viewModel, activity = this)
            }
        }
    }
}
