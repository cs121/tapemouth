#pragma once
#include "genetics/Growth.h"
#include <functional>
#include <thread>
#include <optional>
#include <vector>

namespace helix {
// The message thread owns the history. The worker only writes to staging.
class Lab {
public:
    bool open=false;  // the window shows the Lab
    int shown=-1, heard=-1;
    std::vector<Generation> history;
    std::atomic<int> progress{0};

    Generation* generation() { return shown<0 ? nullptr : &history[static_cast<size_t>(shown)]; }
    bool running() const { return worker.joinable(); }
    void start(Genome parent,float amount,int family) {
        run([this,parent,amount,family,seq=sequence](std::stop_token stop) { return evolve(parent,amount,family,seq,stop,&progress); });
        growing=false;
    }
    // Looks for the sound of a recording, or goes on from the generation that already did.
    void grow(Genome parent,std::shared_ptr<const Recording> recording) {
        if (running() || !recording) return;
        std::vector<Genome> more;
        if (auto* g=generation(); g && g->recording==recording)
            for (size_t i=0;i<g->size;++i) more.push_back(g->children[i].genome);
        takes.push_back(recording);
        run([this,parent,recording,more,seq=sequence](std::stop_token stop) { return helix::grow(parent,recording,seq,more,stop,&progress); });
        growing=true;
    }
    bool poll() {
        if (!running() || !ready.load(std::memory_order_acquire)) return false;
        worker.join();
        if (worker.get_stop_token().stop_requested() || staging.size==0) {
            failed=true;
            return true;
        }
        failed=false;
        if (history.size()>=64) history.erase(history.begin());
        history.push_back(staging);
        shown=static_cast<int>(history.size()-1);
        heard=-1;
        return true;
    }
    void cancel() { if (running()) worker.request_stop(); }
    bool failed=false, growing=false;
private:
    void run(std::function<Generation(std::stop_token)> job) {
        if (running()) return;
        ++sequence;
        progress.store(0);
        ready.store(false);
        heard=-1;
        worker=std::jthread([this,job=std::move(job)](std::stop_token stop) {
            try { staging=job(stop); }
            catch (...) { staging={}; }
            ready.store(true,std::memory_order_release);
        });
    }
    std::vector<std::shared_ptr<const Recording>> takes;  // kept to the end, because the audio thread may still play one
    uint32_t sequence=0;
    Generation staging;
    std::atomic<bool> ready{false};
    // Destroy the thread before the storage it publishes into.
    std::jthread worker;
};
}
