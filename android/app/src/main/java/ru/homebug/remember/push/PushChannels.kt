package ru.homebug.remember.push

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context

/** Notification channel shared by FCM messages and local notifications. */
object PushChannels {

    const val REMINDERS = "remember_reminders"

    /** Create the reminders channel once; safe to call on every app start. */
    fun ensure(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        if (manager.getNotificationChannel(REMINDERS) != null) return

        val channel = NotificationChannel(
            REMINDERS,
            "Напоминания",
            NotificationManager.IMPORTANCE_HIGH,
        ).apply {
            description = "Напоминания о платежах и событиях"
        }
        manager.createNotificationChannel(channel)
    }
}
