// Helpers that compute channels side by side with the audio thread. They only take work, they never decide anything:
// which channels may run together is fixed in the graph, and the result does not depend on the number of helpers.
#pragma once
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <memory>
#include <thread>
#include <vector>
#if defined(_M_X64) || defined(__SSE2__)
#include <emmintrin.h>
#endif

struct Pool {
    // `prepare` runs once in each helper and `offline` renders use every helper at any load.
    Pool(int size, bool offline, void (*prepare)()) : offline(offline), helpers(static_cast<size_t>(std::max(0, size))) {
        for (auto& h : helpers) h.thread = std::thread([this, &h, prepare] { prepare(), live(h); });
    }
    ~Pool() {
        quit = true;
        for (auto& h : helpers) h.gate.fetch_add(2), h.gate.notify_one();
        for (auto& h : helpers) h.thread.join();
    }
    Pool(const Pool&) = delete;
    Pool& operator=(const Pool&) = delete;

    // Small projects stay on the audio thread. `demand` is the work of all channels as a share of the time there is.
    int useful(float demand) const {
        const int all = static_cast<int>(helpers.size());
        return offline ? all : demand < 0.15f ? 0 : std::min(all, static_cast<int>(std::ceil(demand * 4)));
    }

    // Between `open` and `close` the helpers stay awake, because waking them takes longer than most channels.
    void open(int count) {
        for (awake = 0; awake < count; ++awake) {
            auto& gate = helpers[static_cast<size_t>(awake)].gate;
            gate.fetch_add(1, std::memory_order_release);  // odd: open
            gate.notify_one();
        }
    }
    void close() {
        while (awake) helpers[static_cast<size_t>(--awake)].gate.fetch_add(1, std::memory_order_release);
    }

    // Calls `work(i)` for every i below `count` and returns when all are done.
    template <typename Work>
    void run(int count, Work& work) {
        context = &work, call = [](void* w, int i) { (*static_cast<Work*>(w))(i); };
        left.store(count, std::memory_order_relaxed);
        // The number of the round keeps a helper that was held up from taking work of the next one by mistake.
        ticket.store((++round << 32) | (static_cast<uint64_t>(count) << 16), std::memory_order_release);
        while (take()) {}
        for (int spins = 0; left.load(std::memory_order_acquire); ++spins) rest(spins);
    }

private:
    struct Helper {
        std::atomic<uint32_t> gate{0};
        char apart[64];  // from the gate of the next one
        std::thread thread;
    };
    bool offline;
    std::atomic<bool> quit{false};
    char before[64];
    std::atomic<uint64_t> ticket{0};  // round, number of channels, next channel
    char between[64];
    std::atomic<int> left{0};
    char after[64];
    uint64_t round = 0;
    int awake = 0;
    void* context = nullptr;
    void (*call)(void*, int) = nullptr;
    std::vector<Helper> helpers;

    bool take() {
        uint64_t now = ticket.load(std::memory_order_acquire);
        while ((now & 0xffff) < (now >> 16 & 0xffff))
            if (ticket.compare_exchange_weak(now, now + 1, std::memory_order_acq_rel, std::memory_order_acquire)) {
                call(context, static_cast<int>(now & 0xffff));
                left.fetch_sub(1, std::memory_order_release);
                return true;
            }
        return false;
    }

    static void rest(int spins) {
        if (spins > 4000) { std::this_thread::yield(); return; }
#if defined(_M_X64) || defined(__SSE2__)
        _mm_pause();
#endif
    }

    void live(Helper& h) {
#if defined(_M_X64) || defined(__SSE2__)
        _mm_setcsr(_mm_getcsr() | 0x8040);  // like the audio thread: no denormal numbers
#endif
        while (!quit) {
            const uint32_t seen = h.gate.load(std::memory_order_acquire);
            if (!(seen & 1)) { h.gate.wait(seen, std::memory_order_acquire); continue; }
            for (int spins = 0; h.gate.load(std::memory_order_acquire) == seen && !quit; ++spins)
                if (take()) spins = 0;
                else rest(spins);
        }
    }
};
