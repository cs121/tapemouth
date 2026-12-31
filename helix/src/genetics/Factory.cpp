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
        // Bank Vintage: the character of classic analogue polysynths and monosynths, built from these genes alone.
        {"Brass","Five Voice Brass",make(8,801,0.730f,{{wave,.5f},{waveB,.5f},{levelB,.85f},{fine,.43f},{fineB,.57f},{attack,.5f},{decay,.78f},{sustain,.58f},{release,.42f},{cutoff,.5f},{resonance,.3f},{contour,1},
            {warmth,.3f},{drift,.3f},{rate,.79f},{vibrato,.1f},{drive,.2f},{spread,.45f},{velocity,.6f},{slope,1}}),"Vintage"},
        {"Brass","Fanfare Stack",make(8,802,0.748f,{{wave,.5f},{waveB,.5f},{levelB,.9f},{waveC,.5f},{levelC,.7f},{pitchC,.75f},{fine,.4f},{fineB,.6f},{fineC,.47f},{attack,.3f},{decay,.6f},{sustain,.88f},{release,.4f},
            {cutoff,.72f},{resonance,.15f},{contour,.22f},{warmth,.1f},{drift,.25f},{drive,.15f},{spread,.8f},{velocity,.45f}}),"Vintage"},
        {"Brass","Rainlight Brass",make(11,803,0.746f,{{wave,.5f},{waveB,.5f},{levelB,.9f},{fine,.44f},{fineB,.56f},{waveC,.25f},{levelC,.3f},{pitchC,.25f},{attack,.6f},{decay,.86f},{sustain,.6f},{release,.72f},{cutoff,.48f},{resonance,.35f},
            {contour,.95f},{warmth,.25f},{drift,.45f},{rate,.77f},{vibrato,.28f},{echo,.55f},{timeEcho,.8f},{regeneration,.65f},{damp,.5f},{spread,.7f}}),"Vintage"},
        {"Brass","Soft Horns",make(8,804,0.750f,{{wave,.4f},{waveB,.5f},{levelB,.6f},{fine,.46f},{fineB,.54f},{waveC,.25f},{levelC,.35f},{attack,.52f},{decay,.7f},{sustain,.7f},{release,.5f},{cutoff,.46f},{resonance,.2f},
            {contour,.75f},{warmth,.55f},{age,.2f},{drift,.3f},{rate,.77f},{vibrato,.14f},{spread,.4f},{slope,.8f}}),"Vintage"},
        {"Strings and Pads","Poly Strings",make(11,805,0.657f,{{wave,.5f},{waveB,1},{pulseB,.5f},{levelB,.75f},{waveC,.5f},{levelC,.55f},{pitchC,.75f},{fine,.41f},{fineB,.59f},{fineC,.53f},{attack,.57f},{decay,.7f},{sustain,.92f},{release,.66f},{cutoff,.73f},
            {resonance,.12f},{contour,.2f},{warmth,.15f},{drift,.35f},{rate,.5f},{vibrato,.12f},{echo,.22f},{timeEcho,.3f},{spread,.85f},{pwm,.55f},{slope,.5f}}),"Vintage"},
        {"Strings and Pads","String Ensemble",make(11,806,0.708f,{{wave,.5f},{waveB,.5f},{levelB,.85f},{waveC,.5f},{levelC,.8f},{pitchC,.75f},{waveD,.5f},{levelD,.65f},{pitchD,.75f},{fine,.36f},{fineB,.64f},{fineC,.38f},{fineD,.62f},{attack,.5f},{decay,.5f},{sustain,1},
            {release,.6f},{cutoff,.74f},{resonance,.05f},{contour,.08f},{warmth,.3f},{drift,.5f},{wobble,.25f},{rate,.6f},{motion,.35f},{spread,.9f},{velocity,.2f}}),"Vintage"},
        {"Strings and Pads","Silk Chorus",make(8,807,0.610f,{{wave,1},{waveB,.75f},{levelB,.55f},{waveC,.5f},{levelC,.8f},{waveD,.75f},{levelD,.45f},{pitchD,.25f},{fine,.42f},{fineB,.5f},{fineC,.58f},{attack,.48f},{decay,.7f},{sustain,.85f},{release,.64f},{cutoff,.65f},
            {resonance,.25f},{contour,.3f},{warmth,.3f},{rate,.47f},{depth,.08f},{motion,.45f},{spread,.8f},{velocity,.4f},{pulse,.5f},{pwm,.6f},{slope,1}}),"Vintage"},
        {"Strings and Pads","Golden Pad",make(11,808,0.656f,{{wave,.5f},{waveB,1},{pulseB,.45f},{levelB,.8f},{waveC,.5f},{levelC,.4f},{pitchC,.6458f},{fine,.43f},{fineB,.57f},{attack,.64f},{decay,.85f},{sustain,.85f},{release,.76f},{cutoff,.62f},{resonance,.3f},
            {contour,.5f},{warmth,.2f},{drift,.3f},{rate,.35f},{depth,.14f},{echo,.4f},{timeEcho,.65f},{regeneration,.5f},{spread,.95f},{pwm,.45f},{slope,1}}),"Vintage"},
        {"Strings and Pads","Sweeping Dawn",make(11,809,0.663f,{{wave,.5f},{waveB,.5f},{levelB,.9f},{waveC,.75f},{levelC,.6f},{pitchC,.25f},{fine,.4f},{fineB,.6f},{attack,.84f},{decay,.97f},{sustain,.3f},{release,.8f},{cutoff,.57f},{resonance,.78f},
            {contour,1},{warmth,.05f},{drift,.4f},{echo,.45f},{timeEcho,.75f},{regeneration,.55f},{spread,.9f},{drive,.2f},{slope,1}}),"Vintage"},
        {"Strings and Pads","Hollow Voices",make(11,810,0.741f,{{wave,1},{pulse,.24f},{waveB,1},{pulseB,.3f},{levelB,.8f},{fine,.43f},{fineB,.57f},{attack,.56f},{decay,.7f},{sustain,.95f},{release,.66f},{cutoff,.56f},{mode,.22f},{resonance,.5f},
            {contour,.12f},{warmth,.3f},{drift,.5f},{rate,.77f},{vibrato,.28f},{noise,.1f},{echo,.35f},{timeEcho,.5f},{spread,.8f},{pwm,.3f}}),"Vintage"},
        {"Keys","Poly Mod Bells",make(6,811,0.937f,{{wave,0},{level,.3f},{indexPM,.78f},{ratio,.705f},{feedback,.1f},{route,.3f},{attack,0},{decay,.93f},{sustain,0},{release,.78f},{cutoff,.82f},{contour,.3f},
            {warmth,0},{echo,.35f},{timeEcho,.6f},{regeneration,.45f},{spread,.7f},{drift,.15f},{velocity,.8f}}),"Vintage"},
        {"Keys","Transistor Piano",make(8,812,0.974f,{{wave,.3f},{waveB,.97f},{pulseB,.3f},{levelB,.5f},{fine,.47f},{fineB,.53f},{attack,0},{decay,.84f},{sustain,.1f},{release,.42f},{cutoff,.63f},{resonance,.2f},{contour,.8f},
            {warmth,.35f},{hit,.15f},{rate,.74f},{motion,.3f},{spread,.35f},{velocity,.9f},{drive,.25f},{slope,.5f}}),"Vintage"},
        {"Keys","Clav Circuit",make(8,813,0.855f,{{wave,.99f},{pulse,.13f},{waveB,.99f},{pulseB,.1f},{levelB,.5f},{pitchB,.75f},{attack,0},{decay,.74f},{sustain,.08f},{release,.2f},{cutoff,.64f},{mode,.18f},
            {resonance,.45f},{contour,.85f},{warmth,0},{hit,.3f},{drive,.3f},{spread,.15f},{velocity,.9f}}),"Vintage"},
        {"Keys","Poly Organ",make(6,814,0.786f,{{wave,.2f},{waveB,.18f},{levelB,.7f},{pitchB,.75f},{waveC,.1f},{levelC,.65f},{pitchC,.8958f},{waveD,.2f},{levelD,.6f},{pitchD,.25f},{attack,.1f},{decay,.4f},{sustain,1},{release,.15f},
            {cutoff,.8f},{contour,0},{resonance,.1f},{warmth,.2f},{hit,.2f},{rate,.81f},{vibrato,.16f},{motion,.25f},{spread,.3f},{velocity,.1f}}),"Vintage"},
        {"Keys","Snap Pluck",make(13,815,0.953f,{{wave,.5f},{waveB,.75f},{levelB,.6f},{waveC,.5f},{levelC,.4f},{pitchC,.75f},{fine,.45f},{fineB,.55f},{attack,0},{decay,.7f},{sustain,0},{release,.5f},{cutoff,.62f},
            {resonance,.4f},{contour,1},{warmth,.1f},{echo,.35f},{timeEcho,.4f},{regeneration,.4f},{spread,.7f},{velocity,.8f},{slope,1}}),"Vintage"},
        {"Leads","Hard Edge Lead",make(13,816,0.664f,{{wave,.5f},{waveB,.5f},{pulseB,.2f},{levelB,1},{pitchB,.5f},{fine,.5f},{fineB,.5f},{attack,0},{decay,.86f},{sustain,.22f},{release,.35f},{cutoff,.84f},{resonance,.2f},{contour,.2f},{warmth,0},
            {drive,.45f},{rate,.8f},{vibrato,.2f},{echo,.25f},{timeEcho,.4f},{spread,.1f},{velocity,.4f},{level,.22f},{hardSync,1},{syncSweep,.62f},{slope,.6f}}),"Vintage"},
        {"Leads","Three Osc Solo",make(13,817,0.618f,{{wave,.5f},{waveB,.5f},{levelB,.85f},{waveC,.75f},{levelC,.75f},{pitchC,.25f},{fine,.45f},{fineB,.55f},{attack,.06f},{decay,.7f},{sustain,.7f},{release,.28f},{cutoff,.64f},{resonance,.4f},{contour,.5f},
            {warmth,.3f},{drive,.55f},{drift,.25f},{rate,.8f},{vibrato,.22f},{echo,.2f},{timeEcho,.5f},{spread,0},{velocity,.3f},{slope,1}}),"Vintage"},
        {"Leads","Square Solo",make(13,818,0.537f,{{wave,.75f},{waveB,.25f},{levelB,.5f},{pitchB,.25f},{attack,.1f},{decay,.5f},{sustain,.9f},{release,.3f},{cutoff,.71f},{resonance,.25f},{contour,.25f},{warmth,.35f},{drive,.3f},
            {drift,.2f},{rate,.8f},{vibrato,.28f},{echo,.35f},{timeEcho,.55f},{regeneration,.45f},{spread,.1f},{velocity,.3f},{slope,1}}),"Vintage"},
        {"Leads","Unison Stack",make(13,819,0.681f,{{wave,.5f},{waveB,.5f},{levelB,.9f},{waveC,.5f},{levelC,.85f},{pitchC,.25f},{waveD,.5f},{levelD,.85f},{pitchD,.25f},{fine,.35f},{fineB,.65f},{fineC,.4f},{fineD,.6f},{attack,.05f},{decay,.75f},{sustain,.75f},{release,.36f},
            {cutoff,.66f},{resonance,.35f},{contour,.5f},{warmth,.15f},{drive,.5f},{drift,.4f},{rate,.79f},{vibrato,.12f},{echo,.2f},{spread,.3f},{velocity,.3f},{slope,1}}),"Vintage"},
        {"Bass","Ladder Bass",make(12,820,0.749f,{{wave,.5f},{waveB,.5f},{levelB,.8f},{waveC,.75f},{levelC,.7f},{pitch,.25f},{pitchB,.25f},{pitchC,.25f},{fine,.46f},{fineB,.54f},{attack,0},{decay,.68f},{sustain,.3f},
            {release,.2f},{cutoff,.54f},{resonance,.55f},{contour,.9f},{warmth,.4f},{drive,.55f},{spread,0},{velocity,.5f},{slope,1}}),"Vintage"},
        {"Bass","Round Pulse Bass",make(12,821,0.926f,{{wave,1},{pulse,.4f},{waveB,.75f},{levelB,.7f},{pitch,.25f},{pitchB,.25f},{fine,.47f},{fineB,.53f},{attack,0},{decay,.66f},{sustain,.35f},{release,.24f},{cutoff,.56f},
            {resonance,.3f},{contour,.8f},{warmth,.3f},{drive,.3f},{spread,0},{velocity,.6f},{pwm,.3f},{rate,.4f},{slope,1}}),"Vintage"},
        {"Bass","Floor Pedals",make(12,822,0.666f,{{wave,.5f},{waveB,.5f},{levelB,.9f},{waveC,.25f},{levelC,.7f},{pitch,.25f},{pitchB,.25f},{pitchC,0},{fine,.42f},{fineB,.58f},{attack,.12f},{decay,.8f},{sustain,.7f},{release,.5f},
            {cutoff,.5f},{resonance,.2f},{contour,.45f},{warmth,.5f},{drive,.5f},{drift,.3f},{spread,0},{velocity,.2f},{slope,1}}),"Vintage"},
        {"Bass","Night Drive Bass",make(12,823,0.764f,{{wave,.5f},{waveB,.75f},{levelB,.85f},{pitch,.25f},{pitchB,.25f},{waveC,.5f},{levelC,.3f},{pitchC,.5f},{attack,0},{decay,.56f},{sustain,.15f},{release,.18f},{cutoff,.6f},
            {resonance,.4f},{contour,.95f},{warmth,.15f},{drive,.4f},{spread,0},{velocity,.7f},{hit,.15f},{slope,1}}),"Vintage"},
        {"Effects","Ring Station",make(1,824,0.805f,{{wave,.25f},{level,.4f},{indexPM,.72f},{ratio,.62f},{feedback,.45f},{route,.7f},{attack,.55f},{decay,.8f},{sustain,.8f},{release,.85f},{cutoff,.58f},{resonance,.6f},{contour,.4f},
            {rate,.3f},{depth,.55f},{vibrato,.35f},{motion,.5f},{echo,.6f},{timeEcho,.7f},{regeneration,.7f},{spread,.8f},{drift,.5f}}),"Vintage"},
    };
    return sounds;
}
}
