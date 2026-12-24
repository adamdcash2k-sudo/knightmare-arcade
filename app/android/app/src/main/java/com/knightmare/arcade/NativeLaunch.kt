package com.knightmare.arcade

import android.app.Activity
import android.content.Intent
import android.util.Log
import android.webkit.JavascriptInterface
import android.webkit.WebView
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.util.zip.ZipInputStream
import kotlin.concurrent.thread

/**
 * M2 embedded-play bridge: window.KnightmareNative.
 * For systems with an embedded core (SNES prototype), downloads the single
 * ROM from the user's own Knightmare server (GET /api/rom) into app cache,
 * unzips it if needed, and opens GameActivity in-process — no RetroArch.
 * Other systems keep the server /api/launch path in the UI.
 */
class NativeLaunch(private val activity: Activity, private val web: WebView) {

    @JavascriptInterface
    fun exitApp() { activity.runOnUiThread { activity.finish() } }

    @JavascriptInterface
    fun launchDescent(server: String): Boolean {
        activity.runOnUiThread {
            activity.startActivity(
                Intent(activity, DescentActivity::class.java)
                    .putExtra("url", server.trimEnd('/') + "/descent/")
            )
        }
        return true
    }

    @JavascriptInterface
    fun isEmbedded(system: String): Boolean = system == "snes"

    /** Async; returns true if the embedded path took the launch. */
    @JavascriptInterface
    fun launchGame(server: String, system: String, file: String, title: String): Boolean {
        if (!isEmbedded(system)) return false
        thread(name = "ka-rom-dl") {
            try {
                val rom = downloadRom(server.trimEnd('/'), system, file)
                Log.i(TAG, "ROM ready: ${rom.absolutePath} (${rom.length()} bytes)")
                activity.runOnUiThread {
                    activity.startActivity(
                        Intent(activity, GameActivity::class.java)
                            .putExtra("romPath", rom.absolutePath)
                            .putExtra("system", system)
                            .putExtra("title", title)
                    )
                }
            } catch (e: Exception) {
                Log.e(TAG, "ROM download failed", e)
                val js = "window.msg&&msg(" +
                    JSONObject.quote("Embedded launch failed: ${e.message}") + ",8000)"
                web.post { web.evaluateJavascript(js, null) }
            }
        }
        return true
    }

    private fun downloadRom(server: String, system: String, file: String): File {
        val url = server + "/api/rom?system=" + URLEncoder.encode(system, "UTF-8") +
            "&file=" + URLEncoder.encode(file, "UTF-8")
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 15000; readTimeout = 120000
            setRequestProperty("User-Agent", "KnightmareArcade/0.2 (embedded SNES)")
        }
        if (conn.responseCode != 200) throw Exception("server HTTP ${conn.responseCode} for ROM")
        val dir = File(activity.cacheDir, "roms/$system").apply { mkdirs() }
        val safeBase = File(file).nameWithoutExtension.replace(Regex("[^A-Za-z0-9._-]"), "_")
        val isZip = file.lowercase().endsWith(".zip")
        if (!isZip) {
            val ext = File(file).extension.lowercase().ifEmpty { "rom" }
            val out = File(dir, "$safeBase.$ext")
            conn.inputStream.use { input -> out.outputStream().use { input.copyTo(it) } }
            if (out.length() == 0L) throw Exception("empty ROM from server")
            return out
        }
        // Zipped ROM (the common library format): extract the ROM entry.
        val romExts = setOf("smc", "sfc", "fig", "swc", "gd3", "gd7", "dx2", "bsx", "nes", "gb", "gbc", "gba", "md", "gen", "bin")
        var found: File? = null
        ZipInputStream(conn.inputStream.buffered()).use { zin ->
            var e = zin.nextEntry
            while (e != null) {
                val name = File(e.name).name
                if (!e.isDirectory && name.substringAfterLast('.', "").lowercase() in romExts) {
                    val ext = name.substringAfterLast('.').lowercase()
                    val out = File(dir, "$safeBase.$ext")
                    out.outputStream().use { zin.copyTo(it) }
                    found = out
                    break
                }
                e = zin.nextEntry
            }
        }
        val rom = found ?: throw Exception("no ROM entry inside $file")
        if (rom.length() == 0L) throw Exception("extracted ROM is empty")
        return rom
    }

    companion object { private const val TAG = "KnightmareNative" }
}
