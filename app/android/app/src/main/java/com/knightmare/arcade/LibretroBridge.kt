package com.knightmare.arcade

import java.nio.ByteBuffer

/** JNI surface of the embedded libretro frontend (cpp/frontend.cpp). */
object LibretroBridge {
    init { System.loadLibrary("knightmare_frontend") }

    external fun nativeLoadCore(corePath: String, systemDir: String, saveDir: String): Boolean
    external fun nativeLoadGame(romPath: String): Boolean
    external fun nativeRunFrame()
    external fun nativeUnload()
    external fun nativeSetButtons(mask: Int)
    external fun nativeFps(): Double
    external fun nativeSampleRate(): Int
    external fun nativeAspect(): Float
    external fun nativeFrameSeq(): Long
    /** Copies latest RGBA frame into [buffer]; returns (w shl 16) or h, 0 if none. */
    external fun nativeCopyFrame(buffer: ByteBuffer): Int
    /** Reads interleaved stereo samples; returns count (0 on timeout). */
    external fun nativeReadAudio(out: ShortArray): Int
    external fun nativeSaveState(path: String): Boolean
    external fun nativeLoadState(path: String): Boolean
    external fun nativeSaveSram(path: String): Boolean
    external fun nativeLoadSram(path: String): Boolean

    // RETRO_DEVICE_ID_JOYPAD_* bit positions
    const val BTN_B = 1 shl 0
    const val BTN_Y = 1 shl 1
    const val BTN_SELECT = 1 shl 2
    const val BTN_START = 1 shl 3
    const val BTN_UP = 1 shl 4
    const val BTN_DOWN = 1 shl 5
    const val BTN_LEFT = 1 shl 6
    const val BTN_RIGHT = 1 shl 7
    const val BTN_A = 1 shl 8
    const val BTN_X = 1 shl 9
    const val BTN_L = 1 shl 10
    const val BTN_R = 1 shl 11
}
