#include "Factory.h"
#include <initializer_list>
#include <utility>

namespace helix {
namespace {
using Change = std::pair<size_t, float>;
// Only oscillators A to D that are named stay audible.
Genome make(int profile, uint32_t seed, float loudness, std::initializer_list<Change> changes) {
    auto g = initial();
    g.profile = profile;
    g.seed = seed;
    auto& p = g.values;
    for (auto i : {levelB, levelC, levelD, noise, partials, indexPM, grains, echo, sweep, hit, depth, vibrato, rough, age, drift, wobble, motion, scatter, stretch}) p[i] = 0;
    p[fine] = p[fineB] = p[fineC] = p[fineD] = .5f;
    p[pitchC] = p[pitchD] = .5f;
    p[output] = loudness;
    for (auto [gene, value] : changes) p[gene] = value;
    return g;
}
}

const std::vector<Sound>& factory() {
    static const std::vector<Sound> sounds{
        {"Bass","Reese Current",make(12,101,0.617f,{{wave,.5f},{waveB,.5f},{levelB,.85f},{fine,.38f},{fineB,.62f},{waveC,0},{levelC,.7f},{pitchC,.25f},{pitch,.25f},{pitchB,.25f},
            {attack,.05f},{sustain,.9f},{release,.35f},{cutoff,.5f},{resonance,.35f},{contour,.3f},{drive,.45f},{spread,.1f},{rate,.2f},{depth,.25f}})},
        {"Bass","Acid Thread",make(12,102,0.842f,{{wave,.5f},{pitch,.25f},{attack,0},{decay,.5f},{sustain,.08f},{release,.25f},{cutoff,.3f},{resonance,.88f},{contour,1},{drive,.55f},{spread,0},{velocity,.8f}})},
        {"Bass","Sub Weight",make(12,103,0.676f,{{wave,.06f},{pitch,.25f},{waveB,.25f},{levelB,.25f},{attack,.08f},{decay,.6f},{sustain,.75f},{release,.3f},{cutoff,.45f},{contour,.2f},{drive,.4f},{spread,0},{hit,.2f}})},
        {"Bass","Rubber Gene",make(12,104,1.0f,{{pitch,.25f},{wave,0},{indexPM,.7f},{ratio,.25f},{feedback,.35f},{attack,0},{decay,.45f},{sustain,.35f},{release,.28f},{cutoff,.42f},{contour,.9f},{resonance,.4f},{spread,0},{drive,.3f}})},
        {"Leads","Neon Saw",make(13,201,0.781f,{{wave,.5f},{waveB,.5f},{levelB,.8f},{waveC,.5f},{levelC,.6f},{pitchC,.75f},{fine,.42f},{fineB,.58f},{attack,.12f},{sustain,.85f},{release,.42f},{cutoff,.82f},{contour,.35f},{warmth,.05f},
            {rate,.79f},{vibrato,.22f},{echo,.35f},{timeEcho,.54f},{regeneration,.45f},{damp,.45f},{spread,.4f}})},
        {"Leads","Glass Wire",make(13,202,0.842f,{{wave,0},{indexPM,.62f},{ratio,.75f},{attack,.05f},{decay,.65f},{sustain,.5f},{release,.5f},{cutoff,.85f},{contour,.2f},{warmth,0},{rate,.78f},{vibrato,.18f},{echo,.4f},{timeEcho,.35f},{spread,.5f}})},
        {"Leads","Howler",make(13,203,0.556f,{{wave,.72f},{waveB,.5f},{levelB,.5f},{pitchB,.6458f},{attack,.2f},{sustain,.9f},{release,.4f},{cutoff,.6f},{resonance,.82f},{contour,.75f},{drive,.5f},{rate,.76f},{vibrato,.3f},{echo,.3f},{spread,.25f}})},
        {"Leads","Thin Pulse",make(13,204,0.635f,{{wave,.95f},{pulse,.2f},{waveB,.95f},{pulseB,.8f},{levelB,.6f},{pitchB,.75f},{attack,.06f},{sustain,.7f},{release,.35f},{cutoff,.88f},{warmth,0},{contour,.2f},{echo,.3f},{timeEcho,.2f},{spread,.35f}})},
        {"Keys","Electric Reed",make(8,301,0.856f,{{wave,.05f},{indexPM,.42f},{ratio,.25f},{route,.6f},{attack,.02f},{decay,.78f},{sustain,.15f},{release,.5f},{cutoff,.68f},{contour,.5f},{warmth,.4f},{velocity,.9f},{rate,.7f},{motion,.25f},{echo,.12f},{spread,.4f},{hit,.12f}})},
        {"Keys","Tine Bells",make(6,302,0.832f,{{level,.15f},{wave,0},{partials,1},{tilt,.75f},{stretch,.62f},{attack,0},{decay,.88f},{sustain,0},{release,.72f},{cutoff,.9f},{contour,.1f},{warmth,0},{echo,.4f},{timeEcho,.6f},{regeneration,.5f},{spread,.8f}})},
        {"Keys","Plucked Genome",make(13,303,0.966f,{{wave,.45f},{waveB,.5f},{levelB,.5f},{pitchB,.75f},{fineB,.55f},{attack,0},{decay,.62f},{sustain,.02f},{release,.45f},{cutoff,.5f},{contour,1},{resonance,.3f},{echo,.35f},{timeEcho,.35f},{regeneration,.4f},{spread,.6f},{hit,.25f}})},
        {"Keys","Frozen Organ",make(6,304,0.716f,{{wave,0},{level,.5f},{levelB,.4f},{waveB,0},{pitchB,.75f},{partials,.8f},{tilt,.85f},{stretch,0},{attack,.12f},{sustain,1},{release,.3f},{cutoff,.8f},{contour,0},{warmth,.1f},{rate,.77f},{motion,.35f},{echo,.2f},{spread,.5f}})},
        {"Pads","Warm Colony",make(8,401,0.776f,{{wave,.5f},{waveB,.5f},{levelB,.85f},{levelC,.5f},{waveC,.25f},{pitchC,.25f},{fine,.42f},{fineB,.58f},{attack,.62f},{sustain,.9f},{release,.72f},{cutoff,.58f},{contour,.4f},{rate,.2f},{depth,.2f},{drift,.4f},{warmth,.4f},{echo,.35f},{spread,.95f}})},
        {"Pads","Aurora Strings",make(11,402,0.708f,{{wave,.5f},{waveB,.5f},{levelB,.8f},{waveC,.5f},{levelC,.65f},{pitchC,.75f},{fine,.4f},{fineB,.6f},{fineC,.46f},{attack,.6f},{sustain,.95f},{release,.7f},{cutoff,.76f},{contour,.25f},{warmth,.05f},{rate,.72f},{vibrato,.15f},{echo,.5f},{timeEcho,.7f},{regeneration,.55f},{spread,1}})},
        {"Pads","Cathedral Breath",make(6,403,0.668f,{{wave,0},{level,.5f},{partials,.75f},{tilt,.6f},{stretch,.12f},{noise,.3f},{attack,.7f},{sustain,.95f},{release,.85f},{cutoff,.7f},{resonance,.45f},{contour,.35f},{echo,.8f},{timeEcho,.85f},{regeneration,.8f},{damp,.5f},{spread,.9f},{rate,.15f},{depth,.2f}})},
        {"Pads","Slow Mutation",make(0,404,1.0f,{{wave,.6f},{levelB,.6f},{waveB,.3f},{pitchB,.6458f},{indexPM,.35f},{ratio,.5f},{attack,.72f},{sustain,.9f},{release,.8f},{cutoff,.62f},{resonance,.55f},{contour,.4f},{rate,.1f},{depth,.6f},{motion,.6f},{grains,.4f},{sizeGrain,.8f},{echo,.5f},{spread,1}})},
        {"Rhythmic","Pulse Runner",make(9,501,0.599f,{{wave,.5f},{waveB,.75f},{levelB,.6f},{pitchB,.25f},{attack,.05f},{sustain,1},{release,.3f},{cutoff,.52f},{resonance,.5f},{contour,.1f},{rate,.76f},{shape,1},{depth,.85f},{warmth,.1f},{echo,.3f},{timeEcho,.54f},{spread,.5f}})},
        {"Rhythmic","Stereo Gallop",make(9,502,0.589f,{{wave,.72f},{levelB,.5f},{waveB,.5f},{pitchB,.75f},{attack,.05f},{sustain,.9f},{release,.35f},{cutoff,.6f},{resonance,.35f},{rate,.84f},{shape,.9f},{depth,.6f},{motion,1},{echo,.45f},{timeEcho,.33f},{regeneration,.55f},{offset,.9f},{spread,.7f}})},
        {"Rhythmic","Machine Heart",make(3,503,0.653f,{{wave,0},{pitch,.25f},{indexPM,.8f},{ratio,.35f},{feedback,.6f},{noise,.25f},{rough,.3f},{attack,.05f},{sustain,1},{release,.4f},{cutoff,.45f},{resonance,.6f},{rate,.7f},{shape,1},{depth,1},{drive,.55f},{echo,.25f},{timeEcho,.54f},{spread,.4f}})},
        {"Textures","Reactor Drone",make(1,601,0.559f,{{wave,.5f},{pitch,.25f},{levelB,.7f},{waveB,.75f},{pitchB,.25f},{fineB,.56f},{levelC,.6f},{waveC,0},{pitchC,0},{noise,.35f},{attack,.7f},{sustain,1},{release,.85f},{cutoff,.4f},{resonance,.7f},{rate,.12f},{depth,.6f},{drive,.45f},{drift,.6f},{echo,.4f},{spread,.8f}})},
        {"Textures","Rain of Cells",make(4,602,1.0f,{{wave,0},{partials,.6f},{tilt,.7f},{stretch,.3f},{grains,1},{sizeGrain,.12f},{density,.55f},{scatter,.85f},{spray,1},{attack,.3f},{sustain,.9f},{release,.8f},{cutoff,.88f},{warmth,0},{echo,.6f},{regeneration,.65f},{spread,1},{motion,.5f}})},
        {"Textures","Deep Signal",make(7,603,1.0f,{{wave,0},{indexPM,.55f},{ratio,.62f},{feedback,.2f},{attack,.5f},{sustain,.9f},{release,.85f},{cutoff,.55f},{resonance,.85f},{mode,.25f},{drive,.5f},{partials,.3f},{rate,.18f},{depth,.8f},{grains,.45f},{scatter,.1f},{sizeGrain,.9f},{echo,.75f},{timeEcho,.8f},{regeneration,.8f},{spread,.9f},{vibrato,.25f}})},
        {"Textures","Swarm",make(10,604,1.0f,{{wave,.6f},{levelB,.7f},{waveB,.5f},{pitchB,.521f},{levelC,.6f},{waveC,.5f},{pitchC,.479f},{attack,.55f},{sustain,.95f},{release,.7f},{cutoff,.65f},{resonance,.5f},{wobble,.9f},{drift,.8f},{rate,.8f},{vibrato,.5f},{grains,.6f},{scatter,.5f},{echo,.4f},{spread,1}})},
        {"Drums","Kick Helix",make(14,701,0.877f,{{wave,0},{pitch,.0f},{level,1},{attack,0},{decay,.52f},{sustain,0},{release,.45f},{sweep,1},{hit,.6f},{cutoff,.75f},{contour,.2f},{drive,.4f},{velocity,.8f},{spread,0},{echo,0}})},
        {"Drums","Dust Snare",make(14,702,0.814f,{{wave,.1f},{level,.6f},{noise,1},{rough,.4f},{attack,0},{decay,.42f},{sustain,0},{release,.35f},{sweep,.45f},{hit,1},{cutoff,.88f},{warmth,0},{contour,.2f},{drive,.45f},{spread,.1f},{echo,.08f}})},
        {"Drums","Metal Shard",make(14,703,0.962f,{{wave,0},{level,.2f},{partials,.6f},{stretch,1},{tilt,1},{indexPM,.8f},{ratio,.66f},{feedback,.5f},{attack,0},{decay,.6f},{sustain,0},{release,.5f},{hit,.7f},{cutoff,.95f},{warmth,0},{contour,0},{spread,.5f},{echo,.25f}})},
        {"Drums","Zap",make(14,704,0.814f,{{wave,.5f},{attack,0},{decay,.38f},{sustain,0},{release,.3f},{sweep,1},{hit,.4f},{cutoff,.7f},{resonance,.7f},{contour,1},{echo,.3f},{timeEcho,.2f},{spread,.3f}})},
    };
    return sounds;
}
}
