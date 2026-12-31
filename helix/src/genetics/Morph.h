#pragma once
#include "Genome.h"
#include <atomic>
#include <optional>
#include <numbers>

namespace helix {
// A is the live, automatable genome. B, C and D are independent project snapshots.
using Corners = std::array<std::optional<Genome>,3>;
struct Morph {
    Corners corners;
    float x=0, y=0, motion=0;
    bool enabled=false;
    bool operator==(const Morph&) const = default;
};
struct XY { float x=0, y=0; };
inline XY orbit(float x,float y,float depth,double phase) noexcept {
    x=unit(x,0); y=unit(y,0); depth=unit(depth,0);
    if (!depth || !std::isfinite(phase)) return {x,y};
    const auto angle=phase*2*std::numbers::pi;
    return {unit(x+.32f*depth*static_cast<float>(std::sin(angle))),
            unit(y+.32f*depth*static_cast<float>(std::cos(angle)))};
}

struct MorphGrid {
    std::array<Values,3> values{};
    unsigned mask=0;
    void assign(const Corners& c) noexcept {
        mask=0;
        for (size_t j=0;j<c.size();++j) if (c[j]) {
            mask|=1u<<j;
            values[j]=c[j]->values;
        }
    }
    Values blend(const Values& a,XY pos) const noexcept {
        if (!(mask&1u)) return a;
        const float x=unit(pos.x,0), y=unit(pos.y,0);
        const auto& b=values[0];
        // With two sounds use X only. A third covers the whole lower edge.
        const auto& c=values[(mask&2u) ? 1 : 2];
        const auto& d=values[(mask&4u) ? 2 : 1];
        Values result;
        for (size_t i=0;i<total;++i) {
            float top=std::lerp(a[i],b[i],x);
            result[i]=(mask&6u) ? std::lerp(top,std::lerp(c[i],d[i],x),y) : top;
        }
        return result;
    }
};

// Writers are serialised by the project mutex. Audio only samples this mailbox
// when a corner changes. An interrupted read leaves the last grid in use.
class MorphMailbox {
    std::array<std::array<std::atomic<float>,total>,3> data{};
    std::atomic<unsigned> version{0}, present{0};
public:
    void publish(const Corners& corners) noexcept {
        version.fetch_add(1);
        unsigned mask=0;
        for (size_t k=0;k<corners.size();++k) if (corners[k]) {
            mask|=1u<<k;
            for (size_t i=0;i<total;++i) data[k][i].store(corners[k]->values[i]);
        }
        present.store(mask);
        version.fetch_add(1);
    }
    bool read(unsigned& seen,MorphGrid& dst) const noexcept {
        const auto start=version.load();
        if (start==seen || (start&1u)) return false;
        MorphGrid next;
        next.mask=present.load();
        for (size_t k=0;k<data.size();++k) if (next.mask&(1u<<k))
            for (size_t i=0;i<total;++i) next.values[k][i]=data[k][i].load();
        if (version.load()!=start) return false;
        dst=next;
        seen=start;
        return true;
    }
};
}
