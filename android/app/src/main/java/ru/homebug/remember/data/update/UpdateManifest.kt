package ru.homebug.remember.data.update

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** Release manifest served from `UPDATE_MANIFEST_URL`. */
@Serializable
data class UpdateManifest(
    @SerialName("version_code") val versionCode: Long,
    @SerialName("version_name") val versionName: String,
    @SerialName("apk_url") val apkUrl: String,
    val sha256: String,
    val changelog: List<String> = emptyList(),
    val mandatory: Boolean = false,
)
