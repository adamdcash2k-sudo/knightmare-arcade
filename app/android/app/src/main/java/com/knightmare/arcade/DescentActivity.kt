package com.knightmare.arcade

import android.annotation.SuppressLint
import android.app.Activity
import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.ViewGroup
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast

/** Descent (Knightmare original, Godot web export) inside Knightmare Arcade.
 *  Served by the user's Knightmare Server at /descent/. Back exits to the
 *  Arcade menu; hold Back or Select+Start opens the Knightmare overlay. */
class DescentActivity : Activity() {
    private lateinit var web: WebView
    private lateinit var overlay: LinearLayout
    private var selectHeld = false
    private var startHeld = false
    private var backDownAt = 0L

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val url = intent.getStringExtra("url") ?: run { finish(); return }
        web = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            webViewClient = WebViewClient()
            webChromeClient = WebChromeClient()
            isFocusable = true
            isFocusableInTouchMode = true
            loadUrl(url)
        }
        overlay = buildOverlay()
        val root = FrameLayout(this)
        root.setBackgroundColor(Color.BLACK)
        val full = ViewGroup.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        root.addView(web, full)
        root.addView(overlay, full)
        setContentView(root)
        web.requestFocus()
        Toast.makeText(this,
            "DESCENT · BACK = exit to Arcade · hold BACK or Select+Start = menu",
            Toast.LENGTH_LONG).show()
    }

    private fun buildOverlay(): LinearLayout {
        val density = resources.displayMetrics.density
        fun dp(v: Int) = (v * density).toInt()
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(0xCC0A0510.toInt())
            setPadding(dp(40), dp(30), dp(40), dp(30))
            visibility = View.GONE
            addView(TextView(this@DescentActivity).apply {
                text = "DESCENT"; setTextColor(Color.WHITE); textSize = 28f
                gravity = Gravity.CENTER; setPadding(0, 0, 0, dp(18))
            })
        }
        fun menuButton(label: String, action: () -> Unit): Button =
            Button(this).apply {
                text = label; textSize = 20f; isFocusable = true
                layoutParams = LinearLayout.LayoutParams(dp(420), dp(64)).apply {
                    topMargin = dp(10)
                }
                setOnClickListener { action() }
            }
        col.addView(menuButton("RESUME") { setOverlay(false) })
        col.addView(menuButton("EXIT TO ARCADE") { finish() })
        return col
    }

    private fun setOverlay(show: Boolean) {
        overlay.visibility = if (show) View.VISIBLE else View.GONE
        if (show) overlay.getChildAt(1)?.requestFocus() else web.requestFocus()
    }

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        val code = event.keyCode
        if (code == KeyEvent.KEYCODE_BUTTON_SELECT) selectHeld = event.action == KeyEvent.ACTION_DOWN
        if (code == KeyEvent.KEYCODE_BUTTON_START) startHeld = event.action == KeyEvent.ACTION_DOWN
        if (selectHeld && startHeld && overlay.visibility != View.VISIBLE) {
            setOverlay(true); return true
        }
        if (code == KeyEvent.KEYCODE_BACK) {
            if (overlay.visibility == View.VISIBLE) {
                if (event.action == KeyEvent.ACTION_DOWN && event.repeatCount == 0) setOverlay(false)
                return true
            }
            if (event.action == KeyEvent.ACTION_DOWN) {
                if (event.repeatCount == 0) backDownAt = event.downTime
                if (event.eventTime - backDownAt > 600) { setOverlay(true); backDownAt = 0L }
                return true
            }
            if (event.action == KeyEvent.ACTION_UP && backDownAt != 0L) {
                backDownAt = 0L; finish(); return true
            }
            return true
        }
        if (overlay.visibility == View.VISIBLE) return super.dispatchKeyEvent(event)
        return super.dispatchKeyEvent(event)
    }
}
