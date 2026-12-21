// Private stdin/stdout protocol: little-endian byte length followed by PCM16 (16 kHz mono) in, UTF-8 out.
// forkdive-speech --probe            prints "gpu" or "cpu"
// forkdive-speech MODEL [--cpu]      serves requests until stdin closes
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>
#include <vector>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#include <windows.h>
#endif
#include "ggml-backend.h"
#include "whisper.h"

static void quiet(ggml_log_level, const char *, void *) {}

static int serve(const char *model, bool gpu) {
    auto cfg = whisper_context_default_params();
    cfg.use_gpu = gpu;
    auto ctx = whisper_init_from_file_with_params(model, cfg);
    if (!ctx) return 5;
    auto opt = whisper_full_default_params(WHISPER_SAMPLING_BEAM_SEARCH);
    opt.beam_search.beam_size = 3;
    opt.language = "tr";
    opt.n_threads = gpu ? 4 : std::clamp((int) std::thread::hardware_concurrency() / 2, 2, 8);
    opt.no_context = true;
    opt.print_progress = opt.print_realtime = opt.print_timestamps = false;
    opt.initial_prompt = "Türkçe bilgisayar komutları. Dur. İptal. Chrome'u aç. Claude, ChatGPT, Spotify, WhatsApp, Discord, Not Defteri, Hesap Makinesi.";
    uint32_t n;
    while (fread(&n, 4, 1, stdin) == 1 && n > 0 && n <= 32 * 32000 && n % 2 == 0) {
        std::vector<int16_t> audio(n / 2);
        if (fread(audio.data(), 1, n, stdin) != n) break;
        std::vector<float> pcm(audio.size());
        std::transform(audio.begin(), audio.end(), pcm.begin(), [](int16_t s) { return s / 32768.0f; });
        if (whisper_full(ctx, opt, pcm.data(), (int) pcm.size())) return 6;
        std::string text;
        for (int i = 0; i < whisper_full_n_segments(ctx); i++) text += whisper_full_get_segment_text(ctx, i);
        uint32_t len = (uint32_t) text.size();
        fwrite(&len, 4, 1, stdout);
        fwrite(text.data(), 1, len, stdout);
        fflush(stdout);
    }
    whisper_free(ctx);
    return 0;
}

static int run(const std::vector<std::string> &args) {
    ggml_backend_load_all();
    if (args.empty()) return 1;
    if (args[0] == "--probe") {
        puts(ggml_backend_dev_by_type(GGML_BACKEND_DEVICE_TYPE_GPU) ? "gpu" : "cpu");
        return 0;
    }
    whisper_log_set(quiet, nullptr);
    return serve(args[0].c_str(), args.size() < 2 || args[1] != "--cpu");
}

#ifdef _WIN32
int wmain(int argc, wchar_t **argv) {
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
    std::vector<std::string> args;
    for (int i = 1; i < argc; i++) {                       // whisper opens UTF-8 paths, also with ç, ş, ğ in the user name
        std::string s(WideCharToMultiByte(CP_UTF8, 0, argv[i], -1, nullptr, 0, nullptr, nullptr), 0);
        WideCharToMultiByte(CP_UTF8, 0, argv[i], -1, s.data(), (int) s.size(), nullptr, nullptr);
        s.pop_back();
        args.push_back(s);
    }
    return run(args);
}
#else
int main(int argc, char **argv) { return run({argv + 1, argv + argc}); }
#endif
