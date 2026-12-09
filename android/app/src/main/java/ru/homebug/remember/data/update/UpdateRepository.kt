package ru.homebug.remember.data.update

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.core.content.FileProvider
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request

/** Result of handing a downloaded APK to the system installer. */
enum class InstallResult { Started, NeedsPermission }

/** Raised for user-visible update failures (download, checksum, install). */
class UpdateException(message: String) : Exception(message)

/** Downloads and installs release APKs without any silent-install tricks. */
class UpdateRepository(
    context: Context,
    private val client: OkHttpClient = defaultClient(),
) {

    private val appContext = context.applicationContext

    suspend fun download(
        manifest: UpdateManifest,
        onProgress: (Float) -> Unit,
    ): File = withContext(Dispatchers.IO) {
        val dir = File(appContext.cacheDir, "updates").apply { mkdirs() }
        val target = File(dir, "remember-${manifest.versionCode}.apk")
        val part = File(dir, "${target.name}.part")
        if (part.exists()) part.delete()

        val request = Request.Builder().url(manifest.apkUrl).build()
        client.newCall(request).execute().use { response ->
            if (!response.isSuccessful) {
                throw UpdateException("Не удалось скачать обновление (${response.code})")
            }
            val body = response.body ?: throw UpdateException("Пустой ответ сервера")
            val total = body.contentLength()
            val digest = MessageDigest.getInstance("SHA-256")
            var downloaded = 0L

            part.outputStream().use { output ->
                body.byteStream().use { input ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val read = input.read(buffer)
                        if (read < 0) break
                        output.write(buffer, 0, read)
                        digest.update(buffer, 0, read)
                        downloaded += read
                        if (total > 0) {
                            onProgress((downloaded.toFloat() / total).coerceIn(0f, 1f))
                        }
                    }
                }
            }

            val actual = digest.digest().toHex()
            if (!actual.equals(manifest.sha256.trim(), ignoreCase = true)) {
                part.delete()
                throw UpdateException("Проверка SHA-256 не пройдена. Файл удалён.")
            }
            if (target.exists()) target.delete()
            if (!part.renameTo(target)) {
                part.delete()
                throw UpdateException("Не удалось сохранить файл обновления")
            }
            onProgress(1f)
            target
        }
    }

    suspend fun verify(file: File, sha256: String): Boolean = withContext(Dispatchers.IO) {
        if (!file.exists()) return@withContext false
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buffer = ByteArray(64 * 1024)
            while (true) {
                val read = input.read(buffer)
                if (read < 0) break
                digest.update(buffer, 0, read)
            }
        }
        digest.digest().toHex().equals(sha256.trim(), ignoreCase = true)
    }

    /** Opens the system installer, or its unknown-sources settings when needed. */
    fun install(file: File): InstallResult {
        if (!appContext.packageManager.canRequestPackageInstalls()) {
            openInstallPermissionSettings()
            return InstallResult.NeedsPermission
        }

        val uri = FileProvider.getUriForFile(
            appContext,
            "${appContext.packageName}.fileprovider",
            file,
        )
        val intent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        appContext.startActivity(intent)
        return InstallResult.Started
    }

    private fun openInstallPermissionSettings() {
        val intent = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES).apply {
            data = Uri.parse("package:${appContext.packageName}")
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        runCatching { appContext.startActivity(intent) }
    }

    private companion object {
        fun defaultClient(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(20, TimeUnit.SECONDS)
            .readTimeout(120, TimeUnit.SECONDS)
            .build()
    }
}

private fun ByteArray.toHex(): String =
    joinToString("") { "%02x".format(it.toInt() and 0xff) }
