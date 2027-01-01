// Lock-free seqlock disk streaming for long audio regions. Small files and live/sampler sounds stay in RAM.
#pragma once
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstring>
#include <map>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>
#include <juce_core/juce_core.h>

constexpr int64_t kInlineMaxFrames = 524288;   // ~4 MiB stereo float32 (~10.9 s @ 48 kHz)
constexpr int64_t kStreamBlockFrames = 8192; // 64 KiB stereo float32 per cache slot
constexpr int kStreamBlocks = 32;            // 262,144 frames (~5.46 s @ 48 kHz, 2 MiB per long file)

struct StreamSlot {
    std::atomic<uint64_t> seq{0};   // even = readable, odd = writer updating
    std::atomic<int64_t> block{-1}; // block index currently stored in `samples`
    float samples[2 * kStreamBlockFrames]{};
};

struct StreamReader {
    std::string path;
    int64_t total_frames = 0;
    std::unique_ptr<StreamSlot[]> slots;
    mutable std::atomic<int64_t> hint{-1};
    mutable std::mutex io_lock;
    juce::FileInputStream file;
    std::vector<float> staging;

    StreamReader(const std::string& file_path, int64_t frames)
        : path(file_path), total_frames(frames), slots(std::make_unique<StreamSlot[]>(kStreamBlocks)),
          file(juce::File(juce::String::fromUTF8(file_path.c_str()))), staging(2 * kStreamBlockFrames, 0.f) {
        if (!file.openedOk()) throw std::runtime_error("Cannot open " + file_path);
    }

    // Audio thread only: lock-free, allocation-free, syscall-free.
    void read_rt(int64_t first, float* out, int64_t count) const {
        if (count <= 0) return;
        int64_t done = 0;
        while (done < count) {
            const int64_t pos = first + done;
            if (pos < 0 || pos >= total_frames) {
                const int64_t step = pos < 0 ? std::min(count - done, -pos) : count - done;
                std::fill_n(out + 2 * done, 2 * step, 0.f);
                done += step;
                continue;
            }
            const int64_t b = pos / kStreamBlockFrames;
            const int64_t offset = pos - b * kStreamBlockFrames;
            const int64_t step = std::min({count - done, kStreamBlockFrames - offset, total_frames - pos});
            const StreamSlot& slot = slots[static_cast<size_t>(b & (kStreamBlocks - 1))];
            const uint64_t s1 = slot.seq.load(std::memory_order_acquire);
            bool ok = false;
            if ((s1 & 1) == 0 && slot.block.load(std::memory_order_relaxed) == b) {
                std::memcpy(out + 2 * done, slot.samples + 2 * offset, static_cast<size_t>(2 * step) * sizeof(float));
                std::atomic_thread_fence(std::memory_order_acquire);
                ok = slot.seq.load(std::memory_order_relaxed) == s1;
            }
            if (!ok) {
                std::fill_n(out + 2 * done, 2 * step, 0.f);
                hint.store(b, std::memory_order_release);
            }
            done += step;
        }
    }

    // Non-audio threads only.
    void ensure_block(int64_t b) {
        const int64_t total_blocks = (total_frames + kStreamBlockFrames - 1) / kStreamBlockFrames;
        if (b < 0 || b >= total_blocks) return;
        StreamSlot& slot = slots[static_cast<size_t>(b & (kStreamBlocks - 1))];
        if (slot.block.load(std::memory_order_acquire) == b) return;
        const std::scoped_lock guard(io_lock);
        if (slot.block.load(std::memory_order_relaxed) == b) return;
        const int64_t frame = b * kStreamBlockFrames;
        const int64_t valid = std::min<int64_t>(kStreamBlockFrames, total_frames - frame);
        const int64_t bytes = valid * 2 * static_cast<int64_t>(sizeof(float));
        file.setPosition(frame * 2 * static_cast<int64_t>(sizeof(float)));
        const int read = file.read(staging.data(), static_cast<int>(bytes));
        if (read < bytes) {
            const int64_t got = std::max(0, read) / static_cast<int64_t>(sizeof(float));
            std::fill(staging.begin() + got, staging.end(), 0.f);
        } else if (valid < kStreamBlockFrames) {
            std::fill(staging.begin() + 2 * valid, staging.end(), 0.f);
        }
        slot.seq.fetch_add(1, std::memory_order_acq_rel);
        std::memcpy(slot.samples, staging.data(), static_cast<size_t>(2 * kStreamBlockFrames) * sizeof(float));
        slot.block.store(b, std::memory_order_relaxed);
        slot.seq.fetch_add(1, std::memory_order_release);
    }

    // Non-audio threads only.
    void ensure_range(int64_t first, int64_t count) {
        if (total_frames <= 0) return;
        const int64_t missed = hint.exchange(-1, std::memory_order_acquire);
        if (missed >= 0) {
            ensure_block(missed);
            ensure_block(missed + 1);
        }
        if (count <= 0) return;
        const int64_t lo = std::clamp<int64_t>(first, 0, total_frames - 1);
        const int64_t hi = std::clamp<int64_t>(first + count - 1, 0, total_frames - 1);
        const int64_t first_block = lo / kStreamBlockFrames;
        const int64_t last_block = std::min<int64_t>(hi / kStreamBlockFrames, first_block + kStreamBlocks - 3);
        for (int64_t b = first_block; b <= last_block; ++b) ensure_block(b);
    }
};

struct Recording {
    std::string path;
    int64_t total_frames = 0;
    std::vector<float> ram;
    std::shared_ptr<StreamReader> stream;

    Recording(const std::string& file_path, bool inline_only) : path(file_path) {
        juce::FileInputStream in(juce::File(juce::String::fromUTF8(file_path.c_str())));
        if (!in.openedOk()) throw std::runtime_error("Cannot open " + file_path);
        const int64_t bytes = in.getTotalLength();
        total_frames = bytes / (2 * static_cast<int64_t>(sizeof(float)));
        if (inline_only || total_frames <= kInlineMaxFrames) {
            ram.resize(static_cast<size_t>(2 * total_frames));
            if (!ram.empty()) {
                const int64_t want = total_frames * 2 * static_cast<int64_t>(sizeof(float));
                in.setPosition(0);
                int64_t done = 0;
                auto* dst = reinterpret_cast<uint8_t*>(ram.data());
                while (done < want) {
                    const int chunk = static_cast<int>(std::min<int64_t>(want - done, 1 << 24));
                    const int got = in.read(dst + done, chunk);
                    if (got <= 0) break;
                    done += got;
                }
            }
        } else {
            stream = std::make_shared<StreamReader>(file_path, total_frames);
        }
    }

    const float* data() const { return ram.empty() ? nullptr : ram.data(); }
    int64_t frames() const { return total_frames; }
};

struct Recordings {
    std::mutex lock;
    std::map<std::pair<std::string, bool>, std::weak_ptr<Recording>> files;
    std::shared_ptr<Recording> open(const std::string& path, bool inline_only = false) {
        const std::scoped_lock guard(lock);
        const auto key = std::make_pair(path, inline_only);
        auto found = files[key].lock();
        if (!found) files[key] = found = std::make_shared<Recording>(path, inline_only);
        return found;
    }
};
