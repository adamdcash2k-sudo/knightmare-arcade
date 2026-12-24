package com.knightmare.arcade

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.view.KeyEvent
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient

/**
 * Knightmare Arcade shell: hosts the shared web UI (assets/ui) fullscreen.
 * The UI talks to the user's own game server (BYO library, set in ⚙ Server).
 * Game launch is delegated to the server today (ADB/intent path proven on
 * Fire TV); native RetroArch intent bridge is the next milestone. M1 adds the
 * Settings/Cores manager (CoreManager.kt) downloading libretro cores
 * from the buildbot into app-private storage.
 */
class MainActivity : Activity() {
    private lateinit var web: WebView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        web = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            webViewClient = WebViewClient()
            webChromeClient = WebChromeClient()
            // M1 core manager bridge: window.KnightmareCores (docs/CORE-BRIDGE.md).
            // Only the bundled local UI is ever loaded, so the bridge is not
            // exposed to remote pages; keep it that way if remote UI loading
            // is ever added (gate on origin first).
            addJavascriptInterface(CoreManager(this@MainActivity, this), "KnightmareCores")
            // M2 embedded SNES bridge: window.KnightmareNative (NativeLaunch.kt).
            addJavascriptInterface(NativeLaunch(this@MainActivity, this), "KnightmareNative")
            isFocusable = true
            isFocusableInTouchMode = true
            loadUrl("file:///android_asset/ui/index.html")
        }
        setContentView(web)
        web.requestFocus()
    }

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        val mapped = when (event.keyCode) {
            KeyEvent.KEYCODE_BUTTON_A, KeyEvent.KEYCODE_BUTTON_START,
            KeyEvent.KEYCODE_DPAD_CENTER -> KeyEvent.KEYCODE_ENTER
            KeyEvent.KEYCODE_BUTTON_B -> KeyEvent.KEYCODE_ESCAPE
            else -> event.keyCode
        }
        if (mapped != event.keyCode) {
            val e = KeyEvent(event.downTime, event.eventTime, event.action, mapped, event.repeatCount)
            web.dispatchKeyEvent(e); return true
        }
        return super.dispatchKeyEvent(event)
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        // D-pad / Enter / Back flow into the web UI's keyboard handlers.
        if (keyCode == KeyEvent.KEYCODE_BACK && web.canGoBack()) {
            web.goBack(); return true
        }
        return super.onKeyDown(keyCode, event)
    }

    companion object {
        /** RetroArch launch intent (verified extras) for the native bridge. */
        fun retroArchIntent(romPath: String, corePath: String): Intent =
            Intent().setClassName(
                "com.retroarch.ra32",
                "com.retroarch.browser.retroactivity.RetroActivityFuture"
            ).putExtra("ROM", romPath).putExtra("LIBRETRO", corePath)
    }
}
