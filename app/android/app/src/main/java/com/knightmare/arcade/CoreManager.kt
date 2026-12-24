package com.knightmare.arcade

import android.content.Context
import android.os.Build
import android.webkit.JavascriptInterface
import android.webkit.WebView
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors
import java.util.zip.ZipInputStream

/**
 * M1 core manager: downloads libretro cores from the official buildbot into
 * app-private storage (filesDir/cores), mirroring RetroArch's "Download a
 * Core" / Core Updater. No cores are bundled with the app; the user fetches
 * them on demand, same model as RetroArch.
 *
 * Verified 2026-12-23 against the live buildbot directory listings for both
 * armeabi-v7a and arm64-v8a:
 *   https://buildbot.libretro.com/nightly/android/latest/<abi>/<file>.zip
 * e.g. .../armeabi-v7a/snes9x_libretro_android.so.zip (HTTP 200).
 * Beetle PSX ships as mednafen_psx_libretro_android.so (beetle_psx* = 404).
 *
 * JS bridge contract: see app/docs/CORE-BRIDGE.md.
 */
object CoreCatalog {
    data class Core(val id: String, val system: String, val name: String, val file: String)

    val CORES: List<Core> = listOf(
        Core("snes9x", "snes", "Snes9x", "snes9x_libretro_android.so"),
        Core("bsnes", "snes", "bsnes", "bsnes_libretro_android.so"),
        Core("fceumm", "nes", "FCEUmm", "fceumm_libretro_android.so"),
        Core("nestopia", "nes", "Nestopia", "nestopia_libretro_android.so"),
        Core("mesen", "nes", "Mesen", "mesen_libretro_android.so"),
        Core("gambatte", "gb", "Gambatte", "gambatte_libretro_android.so"),
        Core("sameboy", "gb", "SameBoy", "sameboy_libretro_android.so"),
        Core("mgba", "gba", "mGBA", "mgba_libretro_android.so"),
        Core("vbam", "gba", "VBA-M", "vbam_libretro_android.so"),
        Core("genesis_plus_gx", "megadrive", "Genesis Plus GX", "genesis_plus_gx_libretro_android.so"),
        Core("picodrive", "megadrive", "PicoDrive", "picodrive_libretro_android.so"),
        Core("mupen64plus_next_gles3", "n64", "Mupen64Plus-Next", "mupen64plus_next_gles3_libretro_android.so"),
        Core("parallel_n64", "n64", "ParaLLEl N64", "parallel_n64_libretro_android.so"),
        Core("pcsx_rearmed", "psx", "PCSX ReARMed", "pcsx_rearmed_libretro_android.so"),
        Core("mednafen_psx", "psx", "Beetle PSX", "mednafen_psx_libretro_android.so"),
        Core("virtualjaguar", "Atari Jaguar", "Virtual Jaguar", "virtualjaguar_libretro_android.so")
    )
    private val byId = CORES.associateBy { it.id }
    fun find(id: String): Core? = byId[id]

    /** First device ABI the buildbot publishes, or null (x86 etc.). */
    fun deviceAbi(): String? =
        Build.SUPPORTED_ABIS.firstOrNull { it == "arm64-v8a" || it == "armeabi-v7a" }

    fun downloadUrl(core: Core, abi: String): String =
        "https://buildbot.libretro.com/nightly/android/latest/$abi/${core.file}.zip"
}

class CoreManager(private val context: Context, private val web: WebView) {
    private val dir: File = File(context.filesDir, "cores").apply { mkdirs() }
    private val io = Executors.newSingleThreadExecutor()
    @Volatile private var busy: String? = null

    private fun metaFile(core: CoreCatalog.Core) = File(dir, core.file + ".json")
    private fun coreFile(core: CoreCatalog.Core) = File(dir, core.file)

    private fun statusJson(core: CoreCatalog.Core): JSONObject {
        val f = coreFile(core)
        val o = JSONObject()
            .put("id", core.id).put("system", core.system)
            .put("name", core.name).put("file", core.file)
            .put("installed", f.isFile && f.length() > 0)
        if (f.isFile) {
            o.put("size", f.length()).put("modified", f.lastModified())
            // version = buildbot nightly date recorded at download time;
            // the .so carries no queryable version without loading it.
            try {
                val m = JSONObject(metaFile(core).readText())
                o.put("version", m.optString("version"))
                o.put("downloadedAt", m.optLong("downloadedAt"))
                o.put("abi", m.optString("abi"))
            } catch (_: Exception) { o.put("version", "") }
        }
        return o
    }

    private fun emit(event: JSONObject) {
        val js = "window.__kaCoreEvent&&window.__kaCoreEvent(" +
            JSONObject.quote(event.toString()) + ")"
        web.post { web.evaluateJavascript(js, null) }
    }

    // ---- JS bridge: window.KnightmareCores (see docs/CORE-BRIDGE.md) ----

    @JavascriptInterface
    fun listCores(): String {
        val arr = JSONArray()
        CoreCatalog.CORES.forEach { arr.put(statusJson(it)) }
        return JSONObject()
            .put("ok", true)
            .put("abi", CoreCatalog.deviceAbi() ?: JSONObject.NULL)
            .put("supportedAbis", JSONArray(Build.SUPPORTED_ABIS.toList()))
            .put("dir", dir.absolutePath)
            .put("busy", busy ?: JSONObject.NULL)
            .put("cores", arr)
            .toString()
    }

    /** Async: returns immediately; progress/result arrive via __kaCoreEvent. */
    @JavascriptInterface
    fun downloadCore(id: String): String {
        val core = CoreCatalog.find(id)
            ?: return JSONObject().put("ok", false).put("error", "unknown core: $id").toString()
        val abi = CoreCatalog.deviceAbi()
            ?: return JSONObject().put("ok", false)
                .put("error", "no buildbot cores for ABI ${Build.SUPPORTED_ABIS.joinToString()}")
                .toString()
        if (busy != null)
            return JSONObject().put("ok", false).put("error", "busy: $busy").toString()
        busy = id
        io.execute {
            try {
                emit(JSONObject().put("id", id).put("status", "downloading").put("progress", 0))
                val url = CoreCatalog.downloadUrl(core, abi)
                val conn = (URL(url).openConnection() as HttpURLConnection).apply {
                    connectTimeout = 20000; readTimeout = 60000
                    setRequestProperty("User-Agent", "KnightmareArcade/0.2 (core manager)")
                }
                if (conn.responseCode != 200)
                    throw Exception("buildbot HTTP ${conn.responseCode} for $url")
                val total = conn.contentLengthLong
                val version = conn.getHeaderField("Last-Modified") ?: ""
                val zipTmp = File(context.cacheDir, core.file + ".zip.part")
                conn.inputStream.use { input ->
                    zipTmp.outputStream().use { out ->
                        val buf = ByteArray(64 * 1024); var done = 0L; var lastPct = -1
                        while (true) {
                            val n = input.read(buf); if (n < 0) break
                            out.write(buf, 0, n); done += n
                            if (total > 0) {
                                val pct = (done * 100 / total).toInt()
                                if (pct != lastPct) {
                                    lastPct = pct
                                    emit(JSONObject().put("id", id)
                                        .put("status", "downloading").put("progress", pct))
                                }
                            }
                        }
                    }
                }
                // Unzip: take only the expected .so entry (zip-slip safe —
                // output name is ours, never taken from the archive).
                val soTmp = File(dir, core.file + ".part")
                var found = false
                ZipInputStream(zipTmp.inputStream().buffered()).use { zin ->
                    var e = zin.nextEntry
                    while (e != null) {
                        if (!e.isDirectory && File(e.name).name == core.file) {
                            soTmp.outputStream().use { zin.copyTo(it) }
                            found = true; break
                        }
                        e = zin.nextEntry
                    }
                }
                zipTmp.delete()
                if (!found || soTmp.length() == 0L) {
                    soTmp.delete(); throw Exception("${core.file} not inside downloaded zip")
                }
                val dest = coreFile(core)
                if (dest.exists()) dest.delete()
                if (!soTmp.renameTo(dest)) { soTmp.copyTo(dest, overwrite = true); soTmp.delete() }
                metaFile(core).writeText(
                    JSONObject().put("version", version).put("abi", abi)
                        .put("url", url).put("downloadedAt", System.currentTimeMillis())
                        .toString()
                )
                emit(JSONObject().put("id", id).put("status", "installed")
                    .put("progress", 100).put("core", statusJson(core)))
            } catch (ex: Exception) {
                emit(JSONObject().put("id", id).put("status", "error")
                    .put("error", ex.message ?: ex.javaClass.simpleName))
            } finally { busy = null }
        }
        return JSONObject().put("ok", true).put("started", id).toString()
    }

    @JavascriptInterface
    fun removeCore(id: String): String {
        val core = CoreCatalog.find(id)
            ?: return JSONObject().put("ok", false).put("error", "unknown core: $id").toString()
        val removed = coreFile(core).delete()
        metaFile(core).delete()
        return JSONObject().put("ok", true).put("removed", removed)
            .put("core", statusJson(core)).toString()
    }

    @JavascriptInterface
    fun corePath(id: String): String {
        val core = CoreCatalog.find(id) ?: return ""
        val f = coreFile(core)
        return if (f.isFile) f.absolutePath else ""
    }
}
