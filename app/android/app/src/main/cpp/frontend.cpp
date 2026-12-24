// Knightmare Arcade embedded libretro frontend (M2 SNES prototype).
// dlopen()s a libretro core .so shipped in jniLibs and drives it in-process:
// video callback -> RGBA frame buffer read by the GL thread, audio callback ->
// ring buffer drained into AudioTrack, input state <- atomic joypad bitmask.
// No RetroArch involved. Core is a separate loadable module; see
// docs/STANDALONE-PLAN.md for per-core license notes (Snes9x: non-commercial
// clauses — must be reviewed/replaced before any commercial release).
#include <jni.h>
#include <android/log.h>
#include <dlfcn.h>
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>
#include <mutex>
#include <atomic>
#include <condition_variable>
#include <chrono>
#include <cstdarg>
#include "libretro.h"

#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, "KnightmareFE", __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "KnightmareFE", __VA_ARGS__)

namespace {

struct Core {
    void* handle = nullptr;
    void (*set_environment)(retro_environment_t) = nullptr;
    void (*set_video_refresh)(retro_video_refresh_t) = nullptr;
    void (*set_audio_sample)(retro_audio_sample_t) = nullptr;
    void (*set_audio_sample_batch)(retro_audio_sample_batch_t) = nullptr;
    void (*set_input_poll)(retro_input_poll_t) = nullptr;
    void (*set_input_state)(retro_input_state_t) = nullptr;
    void (*init)() = nullptr;
    void (*deinit)() = nullptr;
    bool (*load_game)(const retro_game_info*) = nullptr;
    void (*unload_game)() = nullptr;
    void (*run)() = nullptr;
    void (*get_system_av_info)(retro_system_av_info*) = nullptr;
    size_t (*serialize_size)() = nullptr;
    bool (*serialize)(void*, size_t) = nullptr;
    bool (*unserialize)(const void*, size_t) = nullptr;
    void* (*get_memory_data)(unsigned) = nullptr;
    size_t (*get_memory_size)(unsigned) = nullptr;
} g_core;

std::mutex g_mu;                    // guards frame + lifecycle
std::vector<uint8_t> g_frame;       // RGBA8888
unsigned g_frame_w = 0, g_frame_h = 0;
std::atomic<uint64_t> g_frame_seq{0};
enum retro_pixel_format g_pixfmt = RETRO_PIXEL_FORMAT_0RGB1555;
std::string g_system_dir, g_save_dir;
std::atomic<uint32_t> g_buttons{0}; // bit i = RETRO_DEVICE_ID_JOYPAD_i
std::atomic<bool> g_loaded{false};
double g_fps = 60.0;
double g_sample_rate = 32000.0;
float g_aspect = 4.0f / 3.0f;

// Audio ring buffer (interleaved int16 stereo)
constexpr size_t kAudioCap = 1 << 16; // samples (not frames)
int16_t g_audio[kAudioCap];
size_t g_audio_r = 0, g_audio_w = 0;
std::mutex g_audio_mu;
std::condition_variable g_audio_cv;

void audio_push(const int16_t* data, size_t samples) {
    std::lock_guard<std::mutex> lk(g_audio_mu);
    for (size_t i = 0; i < samples; i++) {
        size_t next = (g_audio_w + 1) % kAudioCap;
        if (next == g_audio_r) g_audio_r = (g_audio_r + 1) % kAudioCap; // drop oldest
        g_audio[g_audio_w] = data[i];
        g_audio_w = next;
    }
    g_audio_cv.notify_all();
}

void retro_log(enum retro_log_level level, const char* fmt, ...) {
    char buf[1024];
    va_list ap; va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    __android_log_print(level >= RETRO_LOG_ERROR ? ANDROID_LOG_ERROR : ANDROID_LOG_INFO,
                        "KnightmareCore", "%s", buf);
}

bool env_cb(unsigned cmd, void* data) {
    switch (cmd) {
        case RETRO_ENVIRONMENT_SET_PIXEL_FORMAT:
            g_pixfmt = *static_cast<enum retro_pixel_format*>(data);
            LOGI("pixel format %d", (int)g_pixfmt);
            return true;
        case RETRO_ENVIRONMENT_GET_SYSTEM_DIRECTORY:
            *static_cast<const char**>(data) = g_system_dir.c_str();
            return true;
        case RETRO_ENVIRONMENT_GET_SAVE_DIRECTORY:
            *static_cast<const char**>(data) = g_save_dir.c_str();
            return true;
        case RETRO_ENVIRONMENT_GET_LOG_INTERFACE:
            static_cast<retro_log_callback*>(data)->log = retro_log;
            return true;
        case RETRO_ENVIRONMENT_GET_CAN_DUPE:
            *static_cast<bool*>(data) = true;
            return true;
        case RETRO_ENVIRONMENT_SET_SUPPORT_NO_GAME:
        case RETRO_ENVIRONMENT_SET_VARIABLES:
        case RETRO_ENVIRONMENT_SET_CORE_OPTIONS:
        case RETRO_ENVIRONMENT_SET_CORE_OPTIONS_INTL:
        case RETRO_ENVIRONMENT_SET_CORE_OPTIONS_V2:
        case RETRO_ENVIRONMENT_SET_CORE_OPTIONS_V2_INTL:
        case RETRO_ENVIRONMENT_SET_INPUT_DESCRIPTORS:
        case RETRO_ENVIRONMENT_SET_CONTROLLER_INFO:
        case RETRO_ENVIRONMENT_SET_MESSAGE:
        case RETRO_ENVIRONMENT_SET_MESSAGE_EXT:
        case RETRO_ENVIRONMENT_SET_GEOMETRY:
            return true; // accepted, defaults used
        case RETRO_ENVIRONMENT_SET_SYSTEM_AV_INFO: {
            auto* av = static_cast<retro_system_av_info*>(data);
            if (av->timing.fps > 1) g_fps = av->timing.fps;
            if (av->timing.sample_rate > 1000) g_sample_rate = av->timing.sample_rate;
            if (av->geometry.aspect_ratio > 0.1f) g_aspect = av->geometry.aspect_ratio;
            return true;
        }
        case RETRO_ENVIRONMENT_GET_VARIABLE:
            // No core options exposed yet: report "not set" -> core defaults.
            static_cast<retro_variable*>(data)->value = nullptr;
            return false;
        case RETRO_ENVIRONMENT_GET_VARIABLE_UPDATE:
            *static_cast<bool*>(data) = false;
            return true;
        default:
            return false;
    }
}

void video_cb(const void* data, unsigned width, unsigned height, size_t pitch) {
    if (!data || width == 0 || height == 0) return; // dupe frame
    std::lock_guard<std::mutex> lk(g_mu);
    g_frame.resize((size_t)width * height * 4);
    uint8_t* dst = g_frame.data();
    for (unsigned y = 0; y < height; y++) {
        const uint8_t* row = static_cast<const uint8_t*>(data) + y * pitch;
        for (unsigned x = 0; x < width; x++, dst += 4) {
            uint8_t r, g, b;
            if (g_pixfmt == RETRO_PIXEL_FORMAT_XRGB8888) {
                const uint8_t* p = row + x * 4; // B,G,R,X on little-endian
                b = p[0]; g = p[1]; r = p[2];
            } else if (g_pixfmt == RETRO_PIXEL_FORMAT_RGB565) {
                uint16_t v; memcpy(&v, row + x * 2, 2);
                r = (uint8_t)(((v >> 11) & 31) * 255 / 31);
                g = (uint8_t)(((v >> 5) & 63) * 255 / 63);
                b = (uint8_t)((v & 31) * 255 / 31);
            } else { // 0RGB1555
                uint16_t v; memcpy(&v, row + x * 2, 2);
                r = (uint8_t)(((v >> 10) & 31) * 255 / 31);
                g = (uint8_t)(((v >> 5) & 31) * 255 / 31);
                b = (uint8_t)((v & 31) * 255 / 31);
            }
            dst[0] = r; dst[1] = g; dst[2] = b; dst[3] = 255;
        }
    }
    g_frame_w = width; g_frame_h = height;
    g_frame_seq.fetch_add(1);
}

void audio_sample_cb(int16_t left, int16_t right) {
    int16_t buf[2] = {left, right};
    audio_push(buf, 2);
}
size_t audio_batch_cb(const int16_t* data, size_t frames) {
    audio_push(data, frames * 2);
    return frames;
}
void input_poll_cb() {}
int16_t input_state_cb(unsigned port, unsigned device, unsigned /*index*/, unsigned id) {
    if (port != 0 || device != RETRO_DEVICE_JOYPAD) return 0;
    uint32_t mask = g_buttons.load();
    if (id == RETRO_DEVICE_ID_JOYPAD_MASK) return (int16_t)mask;
    if (id < 16) return (mask & (1u << id)) ? 1 : 0;
    return 0;
}

template <typename T> bool sym(T& fn, const char* name) {
    fn = reinterpret_cast<T>(dlsym(g_core.handle, name));
    if (!fn) LOGE("missing core symbol %s: %s", name, dlerror());
    return fn != nullptr;
}

std::string jstr(JNIEnv* env, jstring s) {
    if (!s) return "";
    const char* c = env->GetStringUTFChars(s, nullptr);
    std::string out = c ? c : "";
    if (c) env->ReleaseStringUTFChars(s, c);
    return out;
}

bool write_file(const std::string& path, const void* data, size_t size) {
    FILE* f = fopen(path.c_str(), "wb");
    if (!f) return false;
    bool ok = fwrite(data, 1, size, f) == size;
    fclose(f);
    return ok;
}
std::vector<uint8_t> read_file(const std::string& path) {
    FILE* f = fopen(path.c_str(), "rb");
    if (!f) return {};
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    std::vector<uint8_t> buf(n > 0 ? (size_t)n : 0);
    if (n > 0 && fread(buf.data(), 1, (size_t)n, f) != (size_t)n) buf.clear();
    fclose(f);
    return buf;
}

} // namespace

extern "C" {

JNIEXPORT jboolean JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeLoadCore(JNIEnv* env, jobject, jstring corePath,
                                                         jstring systemDir, jstring saveDir) {
    std::lock_guard<std::mutex> lk(g_mu);
    if (g_loaded) { LOGE("core already loaded"); return JNI_FALSE; }
    g_system_dir = jstr(env, systemDir);
    g_save_dir = jstr(env, saveDir);
    std::string path = jstr(env, corePath);
    if (!g_core.handle) {
        g_core.handle = dlopen(path.c_str(), RTLD_NOW | RTLD_LOCAL);
        if (!g_core.handle) { LOGE("dlopen %s failed: %s", path.c_str(), dlerror()); return JNI_FALSE; }
        bool ok = sym(g_core.set_environment, "retro_set_environment") &&
                  sym(g_core.set_video_refresh, "retro_set_video_refresh") &&
                  sym(g_core.set_audio_sample, "retro_set_audio_sample") &&
                  sym(g_core.set_audio_sample_batch, "retro_set_audio_sample_batch") &&
                  sym(g_core.set_input_poll, "retro_set_input_poll") &&
                  sym(g_core.set_input_state, "retro_set_input_state") &&
                  sym(g_core.init, "retro_init") && sym(g_core.deinit, "retro_deinit") &&
                  sym(g_core.load_game, "retro_load_game") &&
                  sym(g_core.unload_game, "retro_unload_game") &&
                  sym(g_core.run, "retro_run") &&
                  sym(g_core.get_system_av_info, "retro_get_system_av_info") &&
                  sym(g_core.serialize_size, "retro_serialize_size") &&
                  sym(g_core.serialize, "retro_serialize") &&
                  sym(g_core.unserialize, "retro_unserialize") &&
                  sym(g_core.get_memory_data, "retro_get_memory_data") &&
                  sym(g_core.get_memory_size, "retro_get_memory_size");
        if (!ok) return JNI_FALSE;
    }
    g_core.set_environment(env_cb);
    g_core.set_video_refresh(video_cb);
    g_core.set_audio_sample(audio_sample_cb);
    g_core.set_audio_sample_batch(audio_batch_cb);
    g_core.set_input_poll(input_poll_cb);
    g_core.set_input_state(input_state_cb);
    g_core.init();
    LOGI("core init ok: %s", path.c_str());
    return JNI_TRUE;
}

JNIEXPORT jboolean JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeLoadGame(JNIEnv* env, jobject, jstring romPath) {
    std::string path = jstr(env, romPath);
    std::vector<uint8_t> rom = read_file(path);
    if (rom.empty()) { LOGE("ROM unreadable: %s", path.c_str()); return JNI_FALSE; }
    retro_game_info info{};
    info.path = path.c_str();
    info.data = rom.data();
    info.size = rom.size();
    info.meta = nullptr;
    bool ok;
    {
        std::lock_guard<std::mutex> lk(g_mu);
        ok = g_core.load_game(&info);
        if (ok) {
            retro_system_av_info av{};
            g_core.get_system_av_info(&av);
            if (av.timing.fps > 1) g_fps = av.timing.fps;
            if (av.timing.sample_rate > 1000) g_sample_rate = av.timing.sample_rate;
            if (av.geometry.aspect_ratio > 0.1f) g_aspect = av.geometry.aspect_ratio;
            g_loaded = true;
        }
    }
    LOGI("load_game %s -> %d fps=%.3f rate=%.0f aspect=%.3f", path.c_str(), (int)ok,
         g_fps, g_sample_rate, g_aspect);
    return ok ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT void JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeRunFrame(JNIEnv*, jobject) {
    if (g_loaded) g_core.run();
}

JNIEXPORT void JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeUnload(JNIEnv*, jobject) {
    std::lock_guard<std::mutex> lk(g_mu);
    if (g_loaded) { g_core.unload_game(); g_loaded = false; }
    if (g_core.deinit) g_core.deinit();
    g_buttons = 0;
    {
        std::lock_guard<std::mutex> alk(g_audio_mu);
        g_audio_r = g_audio_w = 0;
    }
    g_audio_cv.notify_all();
    LOGI("core unloaded");
}

JNIEXPORT void JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeSetButtons(JNIEnv*, jobject, jint mask) {
    g_buttons = (uint32_t)mask;
}

JNIEXPORT jdouble JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeFps(JNIEnv*, jobject) { return g_fps; }
JNIEXPORT jint JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeSampleRate(JNIEnv*, jobject) {
    return (jint)g_sample_rate;
}
JNIEXPORT jfloat JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeAspect(JNIEnv*, jobject) { return g_aspect; }
JNIEXPORT jlong JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeFrameSeq(JNIEnv*, jobject) {
    return (jlong)g_frame_seq.load();
}

// Copies latest RGBA frame into a direct ByteBuffer; returns (w<<16)|h, 0 if none.
JNIEXPORT jint JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeCopyFrame(JNIEnv* env, jobject, jobject buffer) {
    std::lock_guard<std::mutex> lk(g_mu);
    if (g_frame.empty()) return 0;
    void* dst = env->GetDirectBufferAddress(buffer);
    jlong cap = env->GetDirectBufferCapacity(buffer);
    if (!dst || cap < (jlong)g_frame.size()) return 0;
    memcpy(dst, g_frame.data(), g_frame.size());
    return (jint)((g_frame_w << 16) | g_frame_h);
}

// Blocking-ish read of interleaved stereo samples; returns samples read (0 on timeout).
JNIEXPORT jint JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeReadAudio(JNIEnv* env, jobject, jshortArray out) {
    jsize cap = env->GetArrayLength(out);
    std::unique_lock<std::mutex> lk(g_audio_mu);
    g_audio_cv.wait_for(lk, std::chrono::milliseconds(100),
                        [] { return g_audio_r != g_audio_w || !g_loaded; });
    size_t avail = (g_audio_w + kAudioCap - g_audio_r) % kAudioCap;
    size_t n = avail < (size_t)cap ? avail : (size_t)cap;
    if (n == 0) return 0;
    std::vector<int16_t> tmp(n);
    for (size_t i = 0; i < n; i++) {
        tmp[i] = g_audio[g_audio_r];
        g_audio_r = (g_audio_r + 1) % kAudioCap;
    }
    lk.unlock();
    env->SetShortArrayRegion(out, 0, (jsize)n, tmp.data());
    return (jint)n;
}

JNIEXPORT jboolean JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeSaveState(JNIEnv* env, jobject, jstring path) {
    if (!g_loaded) return JNI_FALSE;
    size_t size = g_core.serialize_size();
    if (size == 0) return JNI_FALSE;
    std::vector<uint8_t> buf(size);
    if (!g_core.serialize(buf.data(), size)) return JNI_FALSE;
    bool ok = write_file(jstr(env, path), buf.data(), size);
    LOGI("save state %zu bytes -> %d", size, (int)ok);
    return ok ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT jboolean JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeLoadState(JNIEnv* env, jobject, jstring path) {
    if (!g_loaded) return JNI_FALSE;
    std::vector<uint8_t> buf = read_file(jstr(env, path));
    if (buf.empty()) return JNI_FALSE;
    bool ok = g_core.unserialize(buf.data(), buf.size());
    LOGI("load state %zu bytes -> %d", buf.size(), (int)ok);
    return ok ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT jboolean JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeSaveSram(JNIEnv* env, jobject, jstring path) {
    if (!g_loaded) return JNI_FALSE;
    size_t size = g_core.get_memory_size(RETRO_MEMORY_SAVE_RAM);
    void* data = g_core.get_memory_data(RETRO_MEMORY_SAVE_RAM);
    if (!data || size == 0) return JNI_TRUE; // game has no battery save
    return write_file(jstr(env, path), data, size) ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT jboolean JNICALL
Java_com_knightmare_arcade_LibretroBridge_nativeLoadSram(JNIEnv* env, jobject, jstring path) {
    if (!g_loaded) return JNI_FALSE;
    std::vector<uint8_t> buf = read_file(jstr(env, path));
    if (buf.empty()) return JNI_TRUE; // first run, nothing to load
    size_t size = g_core.get_memory_size(RETRO_MEMORY_SAVE_RAM);
    void* data = g_core.get_memory_data(RETRO_MEMORY_SAVE_RAM);
    if (!data || size == 0) return JNI_FALSE;
    memcpy(data, buf.data(), buf.size() < size ? buf.size() : size);
    return JNI_TRUE;
}

} // extern "C"
