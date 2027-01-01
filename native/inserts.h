// Creates the inserts and runs a chain of them.
#pragma once
#include "studio_effects.h"
#include "hardware.h"

inline int effect_latency(int kind, double rate, int oversample) {
    if (kind == kHardware) return oversample;  // the round trip, which was measured
    if (kind == kCompressor || kind == kGate) return kDynamicsDelay;
    if (kind == kLimiter) return LimiterNode::delay(rate, oversample);
    if (kind == kDrive) return Oversampler::delay(oversample);
    if (kind == kVintageEq || kind == kAmp) return Oversampler::delay(2);
    return kind == kPitch ? PitchNode::delay(rate) : 0;
}

inline std::unique_ptr<Node> make_node(int kind, double rate, int option) {
    switch (kind) {
        case kGain: return std::make_unique<GainNode>(rate);
        case kFilter: return std::make_unique<FilterNode>(rate);
        case kChannelEq: return std::make_unique<ChannelEqNode>(rate);
        case kCompressor: if (option > 1) return std::make_unique<CharacterNode>(rate, option); [[fallthrough]];
        case kGate: return std::make_unique<DynamicsNode>(kind, rate);
        case kLimiter: return std::make_unique<LimiterNode>(rate, option);
        case kTremolo: return std::make_unique<TremoloNode>(rate);
        case kDelay: return std::make_unique<DelayNode>(rate);
        case kDrive: return std::make_unique<DriveNode>(rate, option);
        case kCrush: return std::make_unique<CrushNode>(rate);
        case kChorus: return std::make_unique<ChorusNode>(rate);
        case kPhaser: return std::make_unique<PhaserNode>(rate, option);
        case kWidth: return std::make_unique<WidthNode>(rate);
        case kShimmer: return std::make_unique<ShimmerNode>(rate);
        case kConvolution: return std::make_unique<ConvolutionNode>(rate);
        case kPitch: return std::make_unique<PitchNode>(rate);
        case kRack: return std::make_unique<RackNode>(rate, option);
        case kReverb: return std::make_unique<ReverbNode>(rate, option);
        case kVintageEq: return std::make_unique<VintageEqNode>(rate, option);
        case kStereoDelay: return std::make_unique<StereoDelayNode>(rate, option);
        case kMultiband: return std::make_unique<MultibandNode>(rate);
        case kDeEsser: return std::make_unique<DeEsserNode>(rate);
        case kTransient: return std::make_unique<TransientNode>(rate);
        case kAutoFilter: return std::make_unique<AutoFilterNode>(rate, option);
        case kAmp: return std::make_unique<AmpNode>(rate, option);
        case kHardware: return std::make_unique<HardwareNode>(rate, option);
        case kRotary: return std::make_unique<RotaryNode>(rate);
        default: return nullptr;
    }
}

inline void run_effect(const Effect& effect, float* data, int frames, double frame, bool jumped, const float* key) {
    Node& node = *effect.node;
    if (effect.delay) {
        for (int i = 0; i < frames; ++i) {
            node.held.push(data + 2 * i);
            std::memcpy(data + 2 * i, node.held.back(effect.delay), 2 * sizeof(float));
        }
        frame -= effect.delay;
    }
    float dry[2 * kQuantum];
    const int longest = effect.kind == kPlugin ? kQuantum : kBlock;  // plug-ins prefer whole blocks
    while (frames) {
        const int offset = static_cast<int>(node.count % longest), n = std::min(frames, longest - offset % longest);
        const Moment at{frame, node.fresh || jumped};
        double mix = node.mix;
        if (offset == 0 || at.jumped) {
            for (size_t i = 0; i < effect.params.size(); ++i) {
                const Param& p = effect.params[i];
                double& now = node.value[i];
                const double base = p.curve.empty() && node.live_param_on[i].load(std::memory_order_acquire)
                    ? node.live_param[i].load(std::memory_order_relaxed) : p.value;
                const double goal = p.curve.empty() ? base : curve_at(p.curve, frame);
                const bool near = std::abs(goal - now) <= 1e-4 * (std::abs(goal) + 1e-3);
                now = at.jumped || !p.curve.empty() || near || node.discrete(static_cast<int>(i)) ? goal : now + (goal - now) * 0.12;
            }
            node.update(node.value, at);
            if (!effect.irs.empty()) {
                auto next = std::upper_bound(effect.irs.begin() + 1, effect.irs.end(), frame,
                                             [](double f, const IrStep& s) { return f < s.frame; });
                node.respond((next - 1)->ir);
            }
            const double mix_base = effect.mix.curve.empty() && node.live_mix_on.load(std::memory_order_acquire)
                ? node.live_mix.load(std::memory_order_relaxed) : effect.mix.value;
            mix = effect.mix.curve.empty() ? mix_base : curve_at(effect.mix.curve, frame);
            if (at.jumped) node.mix = mix;
        }
        if (node.dry_delay) {
            for (int i = 0; i < n; ++i) node.dry.push(data + 2 * i);
            node.dry.copy(dry, n, node.dry_delay);
        } else {
            std::memcpy(dry, data, 2 * n * sizeof(float));
        }
        if (effect.kind == kRack)
            for (const Effect& child : effect.children) run_effect(child, data, n, frame, jumped, nullptr);
        else node.run(data, n, key);
        if (mix != 1 || node.mix != 1) {
            for (int i = 0; i < n; ++i) {
                const auto wet = static_cast<float>(node.mix + (mix - node.mix) * i / n);
                data[2 * i] = dry[2 * i] + (data[2 * i] - dry[2 * i]) * wet;
                data[2 * i + 1] = dry[2 * i + 1] + (data[2 * i + 1] - dry[2 * i + 1]) * wet;
            }
        }
        if (auto* watched = node.scope.load(std::memory_order_acquire)) watched->push(data, n);
        node.mix = mix;
        node.count += n, node.fresh = false, jumped = false;
        data += 2 * n, frames -= n, frame += n;
        if (key) key += 2 * n;
    }
}
