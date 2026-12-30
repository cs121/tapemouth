#pragma once
#include "genetics/Evolution.h"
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
        if (running()) return;
        progress.store(0);
        ready.store(false);
        heard=-1;
        worker=std::jthread([this,parent,amount,family,seq=sequence++](std::stop_token stop) {
            try { staging=evolve(parent,amount,family,seq,stop,&progress); }
            catch (...) { staging={}; }
            ready.store(true,std::memory_order_release);
        });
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
    bool failed=false;
private:
    uint32_t sequence=0;
    Generation staging;
    std::atomic<bool> ready{false};
    // Destroy the thread before the storage it publishes into.
    std::jthread worker;
};
}
