package ru.homebug.remember.push

import android.util.Log
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking

/** Receives FCM messages and handles token rotation for the Remember client. */
class RememberMessagingService : FirebaseMessagingService() {

    override fun onMessageReceived(message: RemoteMessage) {
        val title = message.notification?.title
            ?: message.data["title"]
            ?: "Напоминание"
        val body = message.notification?.body
            ?: message.data["body"]
            ?: message.data["message"]
            ?: ""
        val type = message.data["type"]?.takeIf { it.isNotBlank() }
        PushNotifier.show(applicationContext, title, body)
        runCatching {
            runBlocking(Dispatchers.IO) {
                NotificationArchive.record(
                    context = applicationContext,
                    title = title,
                    body = body,
                    type = type,
                    messageId = message.messageId,
                )
            }
        }.onFailure { error ->
            Log.w("RememberPush", "Failed to archive notification: ${error.javaClass.simpleName}")
        }
    }

    override fun onNewToken(token: String) {
        runBlocking(Dispatchers.IO) {
            PushRegistrar.onNewToken(applicationContext, token)
        }
    }
}
