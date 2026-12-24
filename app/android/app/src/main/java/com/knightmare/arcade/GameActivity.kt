package com.knightmare.arcade

import android.app.Activity
import android.graphics.Color
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.opengl.GLES20
import android.opengl.GLSurfaceView
import android.os.Bundle
import android.util.Log
import android.view.Gravity
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import javax.microedition.khronos.egl.EGLConfig
import javax.microedition.khronos.opengles.GL10
import kotlin.concurrent.thread

/**
 * In-app game screen (M2 embedded SNES prototype): GLSurfaceView showing the
 * libretro core's video callback as a GL texture, AudioTrack fed from the
 * audio callback ring buffer, gamepad/Fire-remote input, pause overlay with
 * Resume / Save State / Load State / Exit to Arcade. No RetroArch.
 *
 * Extras: romPath (cache file), system ("snes"), title.
 */
class GameActivity : Activity() {
    private lateinit var glView: GLSurfaceView
    private lateinit var overlay: LinearLayout
    private lateinit var overlayTitle: TextView
    @Volatile private var running = false
    @Volatile private var paused = false
    private var emuThread: Thread? = null
    private var audioThread: Thread? = null
    private var audioTrack: AudioTrack? = null
    @Volatile private var buttons = 0
    private lateinit var stateFile: File
    private lateinit var sramFile: File
    private var gameTitle = "Game"

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val romPath = intent.getStringExtra("romPath") ?: run { finish(); return }
        val system = intent.getStringExtra("system") ?: "snes"
        gameTitle = intent.getStringExtra("title") ?: File(romPath).nameWithoutExtension

        val saveDir = File(filesDir, "saves/$system").apply { mkdirs() }
        val stateDir = File(filesDir, "states/$system").apply { mkdirs() }
        val base = File(romPath).nameWithoutExtension.replace(Regex("[^A-Za-z0-9._-]"), "_")
        stateFile = File(stateDir, "$base.state")
        sramFile = File(saveDir, "$base.srm")

        val coreName = when (system) {
            "snes" -> "snes9x_libretro_android.so"
            else -> null
        }
        if (coreName == null) {
            Toast.makeText(this, "No embedded core for $system yet", Toast.LENGTH_LONG).show()
            finish(); return
        }
        // Prefer a core-manager download (filesDir/cores, M1), fall back to
        // the core bundled in jniLibs (extracted to nativeLibraryDir).
        val candidates = listOf(
            File(filesDir, "cores/$coreName"),
            File(applicationInfo.nativeLibraryDir, coreName)
        ).filter { it.isFile }
        Log.i(TAG, "core candidates=$candidates rom=$romPath")
        var okCore = false
        for (c in candidates) {
            if (LibretroBridge.nativeLoadCore(c.absolutePath, filesDir.absolutePath, saveDir.absolutePath)) {
                okCore = true; Log.i(TAG, "core loaded: ${c.absolutePath}"); break
            }
            Log.w(TAG, "core load failed, trying next: ${c.absolutePath}")
        }
        val okGame = okCore && LibretroBridge.nativeLoadGame(romPath)
        if (!okGame) {
            Toast.makeText(this, "Could not start $gameTitle (core/ROM load failed)", Toast.LENGTH_LONG).show()
            LibretroBridge.nativeUnload()
            finish(); return
        }
        LibretroBridge.nativeLoadSram(sramFile.absolutePath)

        glView = GLSurfaceView(this).apply {
            setEGLContextClientVersion(2)
            setRenderer(Renderer())
            renderMode = GLSurfaceView.RENDERMODE_CONTINUOUSLY
            isFocusable = true
        }
        overlay = buildOverlay()
        val root = FrameLayout(this)
        root.setBackgroundColor(Color.BLACK)
        val full = ViewGroup.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        root.addView(glView, full)
        root.addView(overlay, ViewGroup.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        setContentView(root)
        glView.requestFocus()
        toast("BACK = exit to Arcade · hold BACK or Select+Start = Knightmare menu")
        startThreads()
    }

    private fun buildOverlay(): LinearLayout {
        val density = resources.displayMetrics.density
        fun dp(v: Int) = (v * density).toInt()
        overlayTitle = TextView(this).apply {
            text = gameTitle
            setTextColor(Color.WHITE); textSize = 28f; gravity = Gravity.CENTER
            setPadding(0, 0, 0, dp(18))
        }
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(0xCC0A0510.toInt())
            setPadding(dp(40), dp(30), dp(40), dp(30))
            visibility = View.GONE
            addView(overlayTitle)
        }
        fun menuButton(label: String, action: () -> Unit): Button =
            Button(this).apply {
                text = label; textSize = 20f; isFocusable = true
                layoutParams = LinearLayout.LayoutParams(dp(420), dp(64)).apply {
                    topMargin = dp(10)
                }
                setOnClickListener { action() }
            }
        col.addView(menuButton("RESUME") { setPaused(false) })
        col.addView(menuButton("SAVE STATE") {
            val ok = LibretroBridge.nativeSaveState(stateFile.absolutePath)
            LibretroBridge.nativeSaveSram(sramFile.absolutePath)
            toast(if (ok) "State saved" else "Save failed")
            setPaused(false)
        })
        col.addView(menuButton("LOAD STATE") {
            if (!stateFile.exists()) toast("No saved state yet")
            else toast(if (LibretroBridge.nativeLoadState(stateFile.absolutePath)) "State loaded" else "Load failed")
            setPaused(false)
        })
        col.addView(menuButton("EXIT TO ARCADE") { exitToMenu() })
        return col
    }

    private fun toast(msg: String) = Toast.makeText(this, msg, Toast.LENGTH_SHORT).show()

    private fun setPaused(p: Boolean) {
        paused = p
        overlay.visibility = if (p) View.VISIBLE else View.GONE
        if (p) overlay.getChildAt(1)?.requestFocus() else glView.requestFocus()
        if (p) LibretroBridge.nativeSaveSram(sramFile.absolutePath)
    }

    private fun exitToMenu() {
        LibretroBridge.nativeSaveSram(sramFile.absolutePath)
        finish() // back to MainActivity (the Arcade menu) underneath
    }

    private fun startThreads() {
        running = true
        val fps = LibretroBridge.nativeFps().takeIf { it in 20.0..120.0 } ?: 60.0
        val frameNs = (1_000_000_000.0 / fps).toLong()
        emuThread = thread(name = "ka-emu") {
            var next = System.nanoTime()
            while (running) {
                if (paused) { Thread.sleep(30); next = System.nanoTime(); continue }
                LibretroBridge.nativeRunFrame()
                next += frameNs
                val sleepNs = next - System.nanoTime()
                if (sleepNs > 0) Thread.sleep(sleepNs / 1_000_000, (sleepNs % 1_000_000).toInt())
                else if (sleepNs < -frameNs * 4) next = System.nanoTime() // drop backlog
            }
        }
        val rate = LibretroBridge.nativeSampleRate().takeIf { it in 8000..96000 } ?: 32000
        val minBuf = AudioTrack.getMinBufferSize(rate, AudioFormat.CHANNEL_OUT_STEREO, AudioFormat.ENCODING_PCM_16BIT)
        audioTrack = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_GAME)
                .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
            .setAudioFormat(AudioFormat.Builder()
                .setSampleRate(rate)
                .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
            .setBufferSizeInBytes(maxOf(minBuf * 2, rate / 2))
            .setTransferMode(AudioTrack.MODE_STREAM)
            .build()
        audioTrack?.play()
        audioThread = thread(name = "ka-audio") {
            val buf = ShortArray(2048)
            while (running) {
                val n = LibretroBridge.nativeReadAudio(buf)
                if (n > 0 && !paused) audioTrack?.write(buf, 0, n)
                else if (n == 0) Thread.sleep(5)
            }
        }
    }

    override fun onPause() {
        super.onPause()
        if (::glView.isInitialized) glView.onPause()
        if (::sramFile.isInitialized) LibretroBridge.nativeSaveSram(sramFile.absolutePath)
    }

    override fun onResume() {
        super.onResume()
        if (::glView.isInitialized) glView.onResume()
    }

    override fun onDestroy() {
        running = false
        emuThread?.join(500)
        audioThread?.join(500)
        audioTrack?.stop(); audioTrack?.release(); audioTrack = null
        LibretroBridge.nativeUnload()
        super.onDestroy()
    }

    // ---- input: Xbox-style pad + Fire TV remote ----
    private fun mapKey(code: Int): Int = when (code) {
        KeyEvent.KEYCODE_DPAD_UP -> LibretroBridge.BTN_UP
        KeyEvent.KEYCODE_DPAD_DOWN -> LibretroBridge.BTN_DOWN
        KeyEvent.KEYCODE_DPAD_LEFT -> LibretroBridge.BTN_LEFT
        KeyEvent.KEYCODE_DPAD_RIGHT -> LibretroBridge.BTN_RIGHT
        // Xbox layout -> SNES layout by position: A(bottom)=B, B(right)=A, X(left)=Y, Y(top)=X
        KeyEvent.KEYCODE_BUTTON_A -> LibretroBridge.BTN_B
        KeyEvent.KEYCODE_BUTTON_B -> LibretroBridge.BTN_A
        KeyEvent.KEYCODE_BUTTON_X -> LibretroBridge.BTN_Y
        KeyEvent.KEYCODE_BUTTON_Y -> LibretroBridge.BTN_X
        KeyEvent.KEYCODE_BUTTON_L1 -> LibretroBridge.BTN_L
        KeyEvent.KEYCODE_BUTTON_R1 -> LibretroBridge.BTN_R
        KeyEvent.KEYCODE_BUTTON_START -> LibretroBridge.BTN_START
        KeyEvent.KEYCODE_BUTTON_SELECT -> LibretroBridge.BTN_SELECT
        // Fire remote: center/enter = SNES B (jump/confirm), play/pause handled as pause below
        KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER,
        KeyEvent.KEYCODE_NUMPAD_ENTER -> LibretroBridge.BTN_B
        KeyEvent.KEYCODE_MEDIA_REWIND -> LibretroBridge.BTN_Y
        KeyEvent.KEYCODE_MEDIA_FAST_FORWARD -> LibretroBridge.BTN_A
        else -> 0
    }

    private var selectHeld = false
    private var startHeld = false
    private var backDownAt = 0L
    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        val code = event.keyCode
        // Select+Start combo -> Knightmare pause overlay
        if (code == KeyEvent.KEYCODE_BUTTON_SELECT) selectHeld = event.action == KeyEvent.ACTION_DOWN
        if (code == KeyEvent.KEYCODE_BUTTON_START) startHeld = event.action == KeyEvent.ACTION_DOWN
        if (selectHeld && startHeld && !paused) { setPaused(true); return true }
        if (code == KeyEvent.KEYCODE_BACK) {
            if (paused) {
                if (event.action == KeyEvent.ACTION_DOWN && event.repeatCount == 0) setPaused(false)
                return true
            }
            // Long-press BACK -> overlay; short BACK -> exit to Arcade menu
            if (event.action == KeyEvent.ACTION_DOWN) {
                if (event.repeatCount == 0) backDownAt = event.downTime
                if (event.eventTime - backDownAt > 600) { setPaused(true); backDownAt = 0L }
                return true
            }
            if (event.action == KeyEvent.ACTION_UP && backDownAt != 0L) {
                backDownAt = 0L; exitToMenu(); return true
            }
            return true
        }
        if (event.action == KeyEvent.ACTION_DOWN && event.repeatCount == 0) {
            when (code) {
                KeyEvent.KEYCODE_MENU,
                KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, KeyEvent.KEYCODE_BUTTON_MODE -> {
                    setPaused(!paused); return true
                }
            }
        }
        if (paused) return super.dispatchKeyEvent(event) // overlay focus nav
        val bit = mapKey(code)
        if (bit != 0) {
            buttons = if (event.action == KeyEvent.ACTION_DOWN) buttons or bit else buttons and bit.inv()
            LibretroBridge.nativeSetButtons(buttons)
            return true
        }
        return super.dispatchKeyEvent(event)
    }

    override fun onGenericMotionEvent(event: MotionEvent): Boolean {
        if (event.action == MotionEvent.ACTION_MOVE) {
            val hx = event.getAxisValue(MotionEvent.AXIS_HAT_X)
            val hy = event.getAxisValue(MotionEvent.AXIS_HAT_Y)
            val ax = event.getAxisValue(MotionEvent.AXIS_X)
            val ay = event.getAxisValue(MotionEvent.AXIS_Y)
            var b = buttons and (LibretroBridge.BTN_UP or LibretroBridge.BTN_DOWN or
                LibretroBridge.BTN_LEFT or LibretroBridge.BTN_RIGHT).inv()
            if (hx < -0.5f || ax < -0.5f) b = b or LibretroBridge.BTN_LEFT
            if (hx > 0.5f || ax > 0.5f) b = b or LibretroBridge.BTN_RIGHT
            if (hy < -0.5f || ay < -0.5f) b = b or LibretroBridge.BTN_UP
            if (hy > 0.5f || ay > 0.5f) b = b or LibretroBridge.BTN_DOWN
            if (b != buttons) { buttons = b; LibretroBridge.nativeSetButtons(buttons) }
            return true
        }
        return super.onGenericMotionEvent(event)
    }

    // ---- GL renderer: fullscreen quad, letterboxed to core aspect ----
    private inner class Renderer : GLSurfaceView.Renderer {
        private var program = 0
        private var texId = 0
        private var lastSeq = -1L
        private var viewW = 1
        private var viewH = 1
        private val frameBuf: ByteBuffer =
            ByteBuffer.allocateDirect(1024 * 1024 * 4).order(ByteOrder.nativeOrder())
        private val verts: FloatBuffer = ByteBuffer.allocateDirect(16 * 4)
            .order(ByteOrder.nativeOrder()).asFloatBuffer().apply {
                // x, y, u, v  (v flipped: framebuffer row 0 is top)
                put(floatArrayOf(
                    -1f, -1f, 0f, 1f,
                     1f, -1f, 1f, 1f,
                    -1f,  1f, 0f, 0f,
                     1f,  1f, 1f, 0f))
                position(0)
            }

        override fun onSurfaceCreated(gl: GL10?, config: EGLConfig?) {
            val vs = """
                attribute vec2 aPos; attribute vec2 aUv; varying vec2 vUv;
                uniform vec2 uScale;
                void main(){ vUv=aUv; gl_Position=vec4(aPos*uScale,0.0,1.0); }
            """.trimIndent()
            val fs = """
                precision mediump float; varying vec2 vUv; uniform sampler2D uTex;
                void main(){ gl_FragColor=texture2D(uTex,vUv); }
            """.trimIndent()
            fun shader(type: Int, src: String): Int {
                val s = GLES20.glCreateShader(type)
                GLES20.glShaderSource(s, src); GLES20.glCompileShader(s)
                return s
            }
            program = GLES20.glCreateProgram().also {
                GLES20.glAttachShader(it, shader(GLES20.GL_VERTEX_SHADER, vs))
                GLES20.glAttachShader(it, shader(GLES20.GL_FRAGMENT_SHADER, fs))
                GLES20.glLinkProgram(it)
            }
            val ids = IntArray(1)
            GLES20.glGenTextures(1, ids, 0); texId = ids[0]
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, texId)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_NEAREST)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_NEAREST)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE)
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE)
            lastSeq = -1
        }

        override fun onSurfaceChanged(gl: GL10?, w: Int, h: Int) {
            viewW = w; viewH = h
            GLES20.glViewport(0, 0, w, h)
        }

        override fun onDrawFrame(gl: GL10?) {
            GLES20.glClearColor(0f, 0f, 0f, 1f)
            GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT)
            val seq = LibretroBridge.nativeFrameSeq()
            if (seq != lastSeq) {
                val packed = LibretroBridge.nativeCopyFrame(frameBuf)
                if (packed != 0) {
                    val w = packed ushr 16; val h = packed and 0xFFFF
                    frameBuf.position(0)
                    GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, texId)
                    GLES20.glTexImage2D(GLES20.GL_TEXTURE_2D, 0, GLES20.GL_RGBA, w, h, 0,
                        GLES20.GL_RGBA, GLES20.GL_UNSIGNED_BYTE, frameBuf)
                    lastSeq = seq
                }
            }
            if (lastSeq < 0) return
            val aspect = LibretroBridge.nativeAspect().takeIf { it > 0.2f } ?: (4f / 3f)
            val viewAspect = viewW.toFloat() / viewH.toFloat()
            val sx = if (viewAspect > aspect) aspect / viewAspect else 1f
            val sy = if (viewAspect > aspect) 1f else viewAspect / aspect
            GLES20.glUseProgram(program)
            GLES20.glUniform2f(GLES20.glGetUniformLocation(program, "uScale"), sx, sy)
            val aPos = GLES20.glGetAttribLocation(program, "aPos")
            val aUv = GLES20.glGetAttribLocation(program, "aUv")
            verts.position(0)
            GLES20.glVertexAttribPointer(aPos, 2, GLES20.GL_FLOAT, false, 16, verts)
            verts.position(2)
            GLES20.glVertexAttribPointer(aUv, 2, GLES20.GL_FLOAT, false, 16, verts)
            GLES20.glEnableVertexAttribArray(aPos)
            GLES20.glEnableVertexAttribArray(aUv)
            GLES20.glActiveTexture(GLES20.GL_TEXTURE0)
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D, texId)
            GLES20.glUniform1i(GLES20.glGetUniformLocation(program, "uTex"), 0)
            GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP, 0, 4)
            GLES20.glDisableVertexAttribArray(aPos)
            GLES20.glDisableVertexAttribArray(aUv)
        }
    }

    companion object { private const val TAG = "KnightmareGame" }
}
