package ru.homebug.remember.data

import java.io.IOException
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException

/**
 * Error returned by the API (or generated locally for transport failures).
 *
 * [code] mirrors the HTTP status code so callers can react to 401/403/404.
 */
class ApiException(val code: Int, override val message: String) : Exception(message)

/** Raised when the remembered device can no longer be used to refresh a session. */
class SessionExpiredException : Exception("Сессия истекла. Войдите снова")

/** Convert any failure into a short Russian message suitable for the UI. */
fun Throwable.userMessage(): String = when (this) {
    is ApiException -> message
    is SessionExpiredException -> message ?: "Сессия истекла. Войдите снова"
    is UnknownHostException -> "Нет связи с сервером"
    is ConnectException -> "Сервер не отвечает"
    is SocketTimeoutException -> "Сервер не отвечает"
    is IOException -> "Ошибка сети. Проверьте подключение"
    else -> message ?: "Неизвестная ошибка"
}
