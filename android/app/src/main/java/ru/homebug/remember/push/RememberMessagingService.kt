package ru.homebug.remember.push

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
        PushNotifier.show(applicationContext, title, body)
    }

    override fun onNewToken(token: String) {
        runBlocking(Dispatchers.IO) {
            PushRegistrar.onNewToken(applicationContext, token)
        }
    }
}
