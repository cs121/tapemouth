#include "Genome.h"

namespace helix {
const std::array<Parameter, total> params {{
    {"waveA","A Wave",.47f}, {"levelA","A Level",.85f}, {"pitchA","A Tune",.5f}, {"fineA","A Fine",.47f}, {"pulseA","A Pulse",.5f},
    {"waveB","B Wave",.25f}, {"levelB","B Level",.63f}, {"pitchB","B Tune",.5f}, {"fineB","B Fine",.56f}, {"pulseB","B Pulse",.44f},
    {"waveC","C Wave",.07f}, {"levelC","C Level",.44f}, {"pitchC","C Tune",.25f}, {"fineC","C Fine",.5f}, {"pulseC","C Pulse",.5f},
    {"waveD","D Wave",.8f}, {"levelD","D Level",.19f}, {"pitchD","D Tune",.75f}, {"fineD","D Fine",.49f}, {"pulseD","D Pulse",.3f},
    {"cutoff","Cutoff",.57f}, {"resonance","Resonance",.28f}, {"mode","Filter",0}, {"contour","Contour",.54f},
    {"noise","Noise",.04f}, {"partials","Partials",.24f}, {"tilt","Tilt",.38f}, {"stretch","Stretch",.04f},
    {"attack","Attack",.18f}, {"decay","Decay",.56f}, {"sustain","Sustain",.71f}, {"release","Release",.55f}, {"hit","Impact",.15f}, {"sweep","Sweep",0},
    {"rate","LFO rate",.34f}, {"depth","Depth",.22f}, {"vibrato","Vibrato",.09f}, {"shape","Shape",0},
    {"indexPM","PM index",.19f}, {"ratio","PM ratio",.25f}, {"feedback","Feedback",.18f}, {"route","Routing",.15f},
    {"size","Size",.45f}, {"density","Density",.37f}, {"position","Position",.43f}, {"scatter","Scatter",.06f}, {"spray","Spray",.29f}, {"grains","Grains",.1f},
    {"spread","Width",.68f}, {"pan","Pan",.5f}, {"motion","Motion",.12f}, {"echo","Echo",.32f}, {"time","Time",.47f}, {"regen","Regen",.44f}, {"damp","Damping",.6f}, {"offset","Offset",.37f},
    {"drive","Drive",.17f}, {"warmth","Warmth",.35f}, {"rough","Roughness",.06f}, {"drift","Drift",.17f}, {"wobble","Wobble",.09f}, {"age","Age",.08f}, {"velocity","Velocity",.7f}, {"output","Output",.68f},
    // Later genes start at 0 and are silent there, so that older sounds stay as they are.
    {"hardSync","Sync",0}, {"syncSweep","Sync sweep",0}, {"pwm","PWM",0}, {"slope","Slope",0},
    {"bright","Bright",.5f}, {"synthetic","Synthetic",.5f}, {"dirty","Dirty",.5f}, {"aggressive","Aggressive",.5f},
    {"evolving","Evolving",.5f}, {"atonal","Atonal",.5f}, {"cold","Cold",.5f}, {"dense","Dense",.5f},
    {"chaotic","Chaotic",.5f}, {"spatial","Spatial",.5f}, {"future","Futuristic",.5f}, {"metallic","Metallic",.5f}
}};
const std::array<const char*, 15> profiles {
    "Alien Atmosphere", "Abandoned Station", "Cyberpunk Noir", "Industrial Machinery",
    "Organic Lifeform", "Deep Space Drone", "Dark Cathedral", "Underwater Texture",
    "Analog Dream", "Mechanical Pulse", "Horror Ambience", "Cinematic Pad", "Bass", "Lead", "Percussion"
};

Genome initial() {
    Genome g;
    for (size_t i = 0; i < total; ++i) g.values[i] = params[i].initial;
    return g;
}

// Output gene per profile: a held note of every profile comes out about equally loud (helix-check --portraits).
static constexpr std::array loudness{1.0f,1.0f,0.846f,0.75f,0.912f,0.837f,0.907f,0.966f,0.961f,0.818f,1.0f,1.0f,0.841f,1.0f,0.841f};

Genome generate(int profile, uint32_t seed) {
    auto g = initial();
    g.seed = seed;
    g.profile = std::clamp(profile, 0, static_cast<int>(profiles.size()) - 1);
    auto& p = g.values;
    switch (g.profile) {
        case 0: p[indexPM]=.5f; p[ratio]=.66f; p[partials]=.5f; p[stretch]=.6f; p[tilt]=.7f; p[cutoff]=.8f; p[warmth]=.1f; p[grains]=.4f; p[scatter]=.15f; p[attack]=.51f; p[motion]=.62f; p[echo]=.64f; break;
        case 1: p[noise]=.7f; p[mode]=.2f; p[drive]=.45f; p[attack]=.6f; p[release]=.8f; p[cutoff]=.52f; p[resonance]=.78f; p[rate]=.14f; p[depth]=.6f; p[regeneration]=.76f; p[echo]=.55f; break;
        case 2: p[wave]=.5f; p[waveB]=.55f; p[levelB]=.8f; p[fine]=.42f; p[fineB]=.58f; p[partials]=.05f; p[drive]=.5f; p[cutoff]=.66f; p[resonance]=.45f; p[warmth]=.15f; p[echo]=.49f; break;
        case 3: p[noise]=.43f; p[rough]=.58f; p[feedback]=.63f; p[indexPM]=.72f; p[drive]=.69f; p[ratio]=.56f; p[cutoff]=.78f; p[warmth]=0; p[hit]=.5f; p[attack]=.05f; break;
        case 4: p[wave]=.12f; p[levelD]=0; p[partials]=.1f; p[drift]=.7f; p[wobble]=.44f; p[vibrato]=.3f; p[grains]=.3f; p[depth]=.56f; p[cutoff]=.62f; p[resonance]=.66f; p[contour]=.7f; break;
        case 5: p[pitch]=.25f; p[pitchC]=0; p[levelC]=.8f; p[attack]=.68f; p[release]=.83f; p[rate]=.06f; p[depth]=.5f; p[cutoff]=.46f; p[drive]=.4f; p[sustain]=.92f; break;
        case 6: p[wave]=.05f; p[level]=.5f; p[pitchB]=.6458f; p[levelD]=0; p[noise]=.2f; p[partials]=.8f; p[tilt]=.7f; p[cutoff]=.76f; p[warmth]=.1f; p[echo]=.78f; p[regeneration]=.8f; p[attack]=.53f; p[release]=.93f; break;
        case 7: p[cutoff]=.44f; p[resonance]=.82f; p[depth]=.72f; p[rate]=.25f; p[motion]=.7f; p[grains]=.35f; p[vibrato]=.44f; p[drive]=.35f; p[echo]=.5f; break;
        case 8: p[wave]=.5f; p[waveB]=.54f; p[levelB]=.8f; p[partials]=0; p[fine]=.39f; p[fineB]=.61f; p[warmth]=.45f; p[cutoff]=.64f; p[resonance]=.38f; p[attack]=.38f; p[release]=.67f; break;
        case 9: p[rate]=.71f; p[shape]=.97f; p[depth]=.88f; p[contour]=.16f; p[cutoff]=.6f; p[resonance]=.5f; p[wave]=.86f; p[partials]=.05f; p[attack]=.05f; p[warmth]=.1f; break;
        case 10: p[pitchB]=.521f; p[stretch]=.72f; p[rough]=.3f; p[attack]=.62f; p[scatter]=.5f; p[grains]=.5f; p[partials]=.68f; p[tilt]=.72f; p[cutoff]=.72f; p[warmth]=.1f; p[wobble]=.4f; break;
        case 11: p[wave]=.5f; p[waveB]=.5f; p[levelB]=.8f; p[fine]=.42f; p[fineB]=.58f; p[attack]=.61f; p[release]=.79f; p[spread]=.93f; p[partials]=.3f; p[cutoff]=.72f; p[warmth]=.1f; p[echo]=.58f; break;
        case 12: p[pitch]=.25f; p[pitchC]=.25f; p[levelD]=0; p[noise]=0; p[partials]=0; p[attack]=0; p[decay]=.4f; p[release]=.24f; p[echo]=0; p[contour]=.92f; p[cutoff]=.42f; p[resonance]=.45f; p[drive]=.52f; p[spread]=.08f; break;
        case 13: p[wave]=.72f; p[waveB]=.48f; p[partials]=0; p[attack]=.08f; p[cutoff]=.84f; p[warmth]=0; p[vibrato]=.18f; p[rate]=.77f; p[indexPM]=.3f; p[release]=.35f; p[hit]=.3f; break;
        case 14: p[partials]=.5f; p[stretch]=.7f; p[tilt]=.7f; p[attack]=0; p[decay]=.4f; p[sustain]=0; p[hit]=.83f; p[sweep]=.8f; p[noise]=.8f; p[cutoff]=.86f; p[warmth]=0; p[release]=.31f; p[echo]=.08f; break;
    }
    p[output] = loudness[static_cast<size_t>(g.profile)];
    Random r{seed};
    for (auto i : {wave, waveB, fine, fineB, contour, depth, timeEcho, tilt, position, indexPM, cutoff, pulseD})
        p[i] = unit(p[i] + r.bipolar() * (i == fine || i == fineB ? .04f : .115f));
    return g;
}

static bool eligible(const Genome& g, size_t i, int family) {
    return !g.locks[i] && (family < 0 || static_cast<int>(familyOf(i)) == family);
}

Genome mutate(Genome g, uint32_t seed, float strength, int family) {
    strength = unit(strength, 0);
    if (strength == 0) return g;
    Random r{seed};
    size_t candidate = count;
    bool changed = false;
    for (size_t i = 0; i < count; ++i) {
        if (!eligible(g, i, family)) continue;
        const bool sensitive = i == output || i == pan || (i < cutoff && i % 5 == pitch);
        if (candidate == count || (!sensitive && r.uniform() < .18f)) candidate = i;
        if (r.uniform() > (sensitive ? .12f : .49f) + .36f * strength) continue;
        float range = sensitive ? .18f : .82f;
        if (i == fine || i == fineB || i == fineC || i == fineD) range = .25f;
        float next = unit(g.values[i] + range * strength * r.bipolar());
        if (i < cutoff && i % 5 == pitch && strength < .8f)
            next = unit(g.values[i] + (r.uniform() < .5f ? -1 : 1) * (strength > .4f ? .25f : 0));
        changed |= next != g.values[i];
        g.values[i] = next;
    }
    if (candidate == count) return g;
    if (!changed) {
        auto& v = g.values[candidate];
        v += (v < .5f ? 1.f : -1.f) * .3f * strength;
    }
    g.parentA = g.seed;
    g.parentB = 0;
    g.seed = seed;
    return g;
}

Genome cross(const Genome& a, const Genome& b, uint32_t seed, Cross type, float mix, int family) {
    auto g = a;
    Random r{seed};
    mix = unit(mix);
    const auto split = r.next() % (count - 1) + 1;
    bool useB = false;
    for (size_t i = 0; i < total; ++i) {
        if (i < count ? !eligible(a, i, family) : family >= 0) continue;
        switch (type) {
            case Cross::single: useB = i >= split; break;
            case Cross::multi: if ((i % 5) == 0) useB = !useB; break;
            case Cross::uniform: useB = r.uniform() < mix; break;
            case Cross::blend: g.values[i] = std::lerp(a.values[i], b.values[i], mix); continue;
        }
        if (useB) g.values[i] = b.values[i];
    }
    g.seed = seed;
    g.parentA = a.seed;
    g.parentB = b.seed;
    return g;
}

float distance(const Genome& a, const Genome& b) {
    float sum = 0;
    for (size_t i = 0; i < count; ++i) {
        float d = a.values[i] - b.values[i];
        sum += d*d;
    }
    return std::sqrt(sum / static_cast<float>(count));
}

Genes express(const Values& v) noexcept {
    Genes p;
    for (size_t i = 0; i < count; ++i) p[i] = unit(v[i], params[i].initial);
    auto m = [&](Macro i) { return 2.f * unit(v[count + size_t(i)]) - 1.f; };
    p[cutoff] += .35f*m(bright) + .13f*m(cold) + .1f*m(aggressive);
    p[tilt] += .3f*m(bright) + .2f*m(metallic);
    p[warmth] -= .35f*m(cold) + .2f*m(bright);
    p[drift] += .24f*m(evolving) - .21f*m(synthetic);
    p[drive] += .45f*m(dirty) + .2f*m(aggressive);
    p[noise] += .23f*m(dirty) + .14f*m(atonal);
    p[attack] -= .37f*m(aggressive);
    p[hit] += .36f*m(aggressive);
    p[depth] += .39f*m(evolving) + .18f*m(chaotic);
    p[stretch] += .44f*m(atonal) + .21f*m(metallic);
    p[fineB] += .36f*m(atonal);
    p[levelC] += .27f*m(dense);
    p[levelD] += .26f*m(dense);
    p[partials] += .21f*m(dense) + .2f*m(metallic);
    p[scatter] += .38f*m(chaotic);
    p[grains] += .23f*m(future) + .17f*m(dense);
    p[wobble] += .31f*m(chaotic) - .16f*m(synthetic);
    p[echo] += .41f*m(spatial);
    p[spread] += .34f*m(spatial);
    p[release] += .17f*m(spatial);
    p[age] -= .38f*m(future);
    p[indexPM] += .16f*m(future) + .24f*m(metallic) + .19f*m(synthetic);
    // Air is recessive under heavy drive. Strong partials expose more pitch dispersion.
    p[noise] *= 1.f - .45f*p[drive];
    p[stretch] *= .35f + .65f*unit(p[partials]);
    for (auto& x : p) x = unit(x);
    return p;
}
}
