// Synthetic drums in the manner of classic drum machines and of current productions, written as recipes.
#pragma once
#include "instrument.h"

namespace tapemouth::machines {
// A tone with falling pitch, filtered noise and a cluster of squares, each with its own decay in seconds.
struct Hit {
    const char* name;
    float hz = 0, decay = 0.1f, sweep = 0, bend = 0.03f, hold = 0;       // starts (1 + sweep) times as high
    float ratio = 0, second = 0;                                         // second tone: pitch against the first, level
    float noise = 0, hush = 0.1f, low = 200, high = 14000;               // noise between two frequencies
    float metal = 0, ring = 0.05f, edge = 7000;                          // squares above a frequency
    bool bell = false, claps = false;                                    // two squares instead of six; a volley before the noise
    float click = 0, drive = 0;
};
struct Machine {
    float metal = 1, steps = 0, clock = 0, roof = 20000;  // tuning of the squares; levels, rate and bandwidth of an old converter
    std::array<Hit, 16> hits;
};

inline constexpr std::array<Machine, 8> all{{
    // Vintage: recorded drums from an early sampling machine, eight bits and little treble
    {1.1f, 110, 28000, 12500, {{
        {.name = "Kick", .hz = 60, .decay = 0.1f, .sweep = 1.7f, .bend = 0.016f, .hold = 0.015f, .noise = 0.2f, .hush = 0.01f, .low = 1500, .high = 6000, .click = 0.3f, .drive = 0.5f},
        {.name = "Side Stick", .hz = 1720, .decay = 0.014f, .ratio = 0.27f, .second = 1, .noise = 0.4f, .hush = 0.008f, .low = 900, .high = 7000},
        {.name = "Snare", .hz = 188, .decay = 0.07f, .sweep = 0.4f, .bend = 0.012f, .ratio = 1.72f, .second = 0.6f, .noise = 0.9f, .hush = 0.12f, .low = 500, .high = 8500, .drive = 0.6f},
        {.name = "Clap", .noise = 1, .hush = 0.1f, .low = 700, .high = 4500, .claps = true, .drive = 0.5f},
        {.name = "Tight Snare", .hz = 236, .decay = 0.05f, .sweep = 0.4f, .bend = 0.01f, .ratio = 1.6f, .second = 0.5f, .noise = 0.8f, .hush = 0.07f, .low = 800, .high = 9500, .drive = 0.6f},
        {.name = "Low Tom", .hz = 92, .decay = 0.2f, .sweep = 0.4f, .bend = 0.05f, .ratio = 1.5f, .second = 0.2f, .noise = 0.18f, .hush = 0.03f, .low = 400, .high = 4500, .drive = 0.4f},
        {.name = "Closed Hat", .noise = 0.6f, .hush = 0.028f, .low = 6000, .metal = 0.6f, .ring = 0.026f, .edge = 6200},
        {.name = "Floor Tom", .hz = 70, .decay = 0.24f, .sweep = 0.4f, .bend = 0.055f, .ratio = 1.5f, .second = 0.2f, .noise = 0.18f, .hush = 0.03f, .low = 350, .high = 4000, .drive = 0.4f},
        {.name = "Pedal Hat", .noise = 0.5f, .hush = 0.05f, .low = 5000, .metal = 0.7f, .ring = 0.045f, .edge = 5400},
        {.name = "Mid Tom", .hz = 124, .decay = 0.18f, .sweep = 0.4f, .bend = 0.045f, .ratio = 1.5f, .second = 0.2f, .noise = 0.18f, .hush = 0.03f, .low = 450, .high = 5000, .drive = 0.4f},
        {.name = "Open Hat", .noise = 0.6f, .hush = 0.2f, .low = 6000, .metal = 0.6f, .ring = 0.2f, .edge = 6200},
        {.name = "Cowbell", .hz = 587, .decay = 0.08f, .ratio = 1.46f, .second = 0.8f, .noise = 0.1f, .hush = 0.01f, .low = 2000, .drive = 1.6f},
        {.name = "High Tom", .hz = 166, .decay = 0.16f, .sweep = 0.4f, .bend = 0.04f, .ratio = 1.5f, .second = 0.2f, .noise = 0.18f, .hush = 0.03f, .low = 500, .high = 5500, .drive = 0.4f},
        {.name = "Crash", .noise = 0.9f, .hush = 0.5f, .low = 3000, .metal = 0.5f, .ring = 0.42f, .edge = 3600},
        {.name = "Tambourine", .noise = 0.8f, .hush = 0.06f, .low = 5600, .metal = 0.5f, .ring = 0.08f, .edge = 6800, .claps = true},
        {.name = "Ride", .hz = 3150, .decay = 0.2f, .noise = 0.25f, .hush = 0.3f, .low = 5000, .metal = 0.9f, .ring = 0.38f, .edge = 3800}}}},
    // Vintage: analogue circuits with a long boom
    {1, 0, 0, 16000, {{
        {.name = "Kick", .hz = 48, .decay = 0.38f, .sweep = 1.3f, .bend = 0.01f, .hold = 0.06f, .click = 0.12f, .drive = 0.25f},
        {.name = "Rim", .hz = 1667, .decay = 0.011f, .ratio = 0.273f, .second = 0.8f, .click = 0.3f, .drive = 1},
        {.name = "Snare", .hz = 178, .decay = 0.08f, .ratio = 1.87f, .second = 0.5f, .noise = 0.7f, .hush = 0.09f, .low = 1700, .high = 11000},
        {.name = "Clap", .noise = 1, .hush = 0.11f, .low = 800, .high = 2800, .claps = true, .drive = 0.4f},
        {.name = "Long Snare", .hz = 196, .decay = 0.1f, .ratio = 1.87f, .second = 0.5f, .noise = 0.8f, .hush = 0.18f, .low = 1500, .high = 9000},
        {.name = "Low Tom", .hz = 84, .decay = 0.24f, .sweep = 0.25f, .bend = 0.045f, .noise = 0.06f, .hush = 0.12f, .low = 100, .high = 1200},
        {.name = "Closed Hat", .metal = 1, .ring = 0.022f, .edge = 7600},
        {.name = "Floor Tom", .hz = 65, .decay = 0.28f, .sweep = 0.25f, .bend = 0.05f, .noise = 0.06f, .hush = 0.14f, .low = 80, .high = 1000},
        {.name = "Pedal Hat", .metal = 1, .ring = 0.06f, .edge = 7000},
        {.name = "Mid Tom", .hz = 124, .decay = 0.2f, .sweep = 0.25f, .bend = 0.04f, .noise = 0.06f, .hush = 0.1f, .low = 120, .high = 1500},
        {.name = "Open Hat", .metal = 1, .ring = 0.19f, .edge = 7600},
        {.name = "Cowbell", .metal = 1, .ring = 0.1f, .edge = 480, .bell = true, .drive = 0.5f},
        {.name = "High Conga", .hz = 370, .decay = 0.09f, .sweep = 0.12f, .bend = 0.02f},
        {.name = "Cymbal", .metal = 1, .ring = 0.5f, .edge = 3600},
        {.name = "Claves", .hz = 2500, .decay = 0.018f},
        {.name = "Maracas Ride", .noise = 0.5f, .hush = 0.03f, .low = 6500, .metal = 0.7f, .ring = 0.3f, .edge = 5600}}}},
    // Vintage: the machine of the first warehouses, a hard kick and gritty cymbals
    {1.27f, 0, 0, 17000, {{
        {.name = "Kick", .hz = 50, .decay = 0.18f, .sweep = 3.8f, .bend = 0.02f, .hold = 0.03f, .noise = 0.06f, .hush = 0.008f, .low = 2000, .click = 0.5f, .drive = 1.3f},
        {.name = "Rim", .hz = 505, .decay = 0.014f, .ratio = 2.13f, .second = 0.9f, .noise = 0.3f, .hush = 0.008f, .low = 1500, .drive = 2},
        {.name = "Snare", .hz = 186, .decay = 0.07f, .sweep = 0.7f, .bend = 0.012f, .ratio = 1.76f, .second = 0.6f, .noise = 0.85f, .hush = 0.12f, .low = 1200, .high = 12000, .drive = 0.8f},
        {.name = "Clap", .noise = 1, .hush = 0.1f, .low = 1000, .high = 5200, .claps = true, .drive = 0.8f},
        {.name = "Snap Snare", .hz = 232, .decay = 0.05f, .sweep = 0.8f, .bend = 0.01f, .ratio = 1.76f, .second = 0.5f, .noise = 1, .hush = 0.075f, .low = 1800, .drive = 0.8f},
        {.name = "Low Tom", .hz = 86, .decay = 0.2f, .sweep = 0.8f, .bend = 0.04f, .noise = 0.08f, .hush = 0.02f, .low = 800, .click = 0.15f, .drive = 0.7f},
        {.name = "Closed Hat", .noise = 0.8f, .hush = 0.03f, .low = 7000, .metal = 0.5f, .ring = 0.03f, .edge = 8000, .drive = 0.6f},
        {.name = "Floor Tom", .hz = 68, .decay = 0.23f, .sweep = 0.8f, .bend = 0.045f, .noise = 0.08f, .hush = 0.02f, .low = 700, .click = 0.15f, .drive = 0.7f},
        {.name = "Pedal Hat", .noise = 0.7f, .hush = 0.055f, .low = 6500, .metal = 0.6f, .ring = 0.05f, .edge = 7200, .drive = 0.6f},
        {.name = "Mid Tom", .hz = 118, .decay = 0.18f, .sweep = 0.8f, .bend = 0.035f, .noise = 0.08f, .hush = 0.02f, .low = 900, .click = 0.15f, .drive = 0.7f},
        {.name = "Open Hat", .noise = 0.8f, .hush = 0.17f, .low = 7000, .metal = 0.5f, .ring = 0.18f, .edge = 8000, .drive = 0.6f},
        {.name = "Block", .hz = 760, .decay = 0.04f, .ratio = 1.52f, .second = 0.5f, .click = 0.2f, .drive = 0.6f},
        {.name = "High Tom", .hz = 162, .decay = 0.16f, .sweep = 0.8f, .bend = 0.03f, .noise = 0.08f, .hush = 0.02f, .low = 1000, .click = 0.15f, .drive = 0.7f},
        {.name = "Crash", .noise = 0.9f, .hush = 0.5f, .low = 3800, .metal = 0.7f, .ring = 0.5f, .edge = 4500, .drive = 0.5f},
        {.name = "Shaker", .noise = 1, .hush = 0.035f, .low = 5200, .high = 12000},
        {.name = "Ride", .noise = 0.3f, .hush = 0.22f, .low = 6500, .metal = 1, .ring = 0.4f, .edge = 4800, .drive = 0.5f}}}},
    // Vintage: a small rhythm box, short, thin and friendly
    {1.42f, 0, 0, 10500, {{
        {.name = "Kick", .hz = 59, .decay = 0.085f, .sweep = 0.5f, .bend = 0.01f, .click = 0.25f},
        {.name = "Rim", .hz = 1450, .decay = 0.012f, .ratio = 1.6f, .second = 0.3f},
        {.name = "Snare", .hz = 208, .decay = 0.035f, .noise = 0.9f, .hush = 0.055f, .low = 2400, .high = 9500},
        {.name = "Clap", .noise = 1, .hush = 0.05f, .low = 1200, .high = 3600, .claps = true},
        {.name = "Brush", .noise = 1, .hush = 0.09f, .low = 3200, .high = 8000},
        {.name = "Low Bongo", .hz = 232, .decay = 0.07f, .sweep = 0.08f, .bend = 0.02f},
        {.name = "Closed Hat", .noise = 0.2f, .hush = 0.012f, .low = 8000, .metal = 1, .ring = 0.016f, .edge = 8200},
        {.name = "Low Conga", .hz = 158, .decay = 0.11f, .sweep = 0.1f, .bend = 0.02f},
        {.name = "Maracas", .noise = 1, .hush = 0.018f, .low = 6000},
        {.name = "Conga", .hz = 206, .decay = 0.09f, .sweep = 0.1f, .bend = 0.02f},
        {.name = "Open Hat", .noise = 0.2f, .hush = 0.08f, .low = 8000, .metal = 1, .ring = 0.1f, .edge = 8000},
        {.name = "Metal Beat", .metal = 1, .ring = 0.05f, .edge = 2600, .bell = true},
        {.name = "High Bongo", .hz = 415, .decay = 0.05f, .sweep = 0.08f, .bend = 0.02f},
        {.name = "Cymbal", .noise = 0.3f, .hush = 0.25f, .low = 6000, .metal = 1, .ring = 0.28f, .edge = 5600},
        {.name = "Claves", .hz = 2250, .decay = 0.016f},
        {.name = "Tambourine", .noise = 0.6f, .hush = 0.05f, .low = 6500, .metal = 0.8f, .ring = 0.07f, .edge = 7200}}}},

    // Modern: tight and bright for pop and fast breaks
    {1.6f, 0, 0, 20000, {{
        {.name = "Kick", .hz = 54, .decay = 0.12f, .sweep = 4.6f, .bend = 0.013f, .hold = 0.03f, .noise = 0.12f, .hush = 0.006f, .low = 3000, .click = 0.6f, .drive = 1.2f},
        {.name = "Rim", .hz = 920, .decay = 0.012f, .ratio = 2.6f, .second = 0.5f, .noise = 0.5f, .hush = 0.03f, .low = 2500, .click = 0.4f, .drive = 1},
        {.name = "Snare", .hz = 204, .decay = 0.085f, .sweep = 1, .bend = 0.01f, .ratio = 1.5f, .second = 0.35f, .noise = 0.9f, .hush = 0.13f, .low = 900, .high = 16000, .click = 0.4f, .drive = 1.6f},
        {.name = "Clap", .noise = 1, .hush = 0.13f, .low = 1200, .high = 11000, .claps = true, .drive = 1.2f},
        {.name = "Ghost Snare", .hz = 262, .decay = 0.04f, .sweep = 0.8f, .bend = 0.008f, .noise = 0.7f, .hush = 0.05f, .low = 1600, .high = 13000, .drive = 0.8f},
        {.name = "Low Tom", .hz = 88, .decay = 0.17f, .sweep = 1.4f, .bend = 0.025f, .noise = 0.15f, .hush = 0.02f, .low = 2000, .click = 0.3f, .drive = 1},
        {.name = "Closed Hat", .noise = 1, .hush = 0.02f, .low = 8200, .high = 18000, .metal = 0.4f, .ring = 0.018f, .edge = 9000},
        {.name = "Floor Tom", .hz = 66, .decay = 0.2f, .sweep = 1.4f, .bend = 0.028f, .noise = 0.15f, .hush = 0.02f, .low = 1800, .click = 0.3f, .drive = 1},
        {.name = "Pedal Hat", .noise = 1, .hush = 0.04f, .low = 7000, .high = 17000, .metal = 0.4f, .ring = 0.035f, .edge = 8000},
        {.name = "Mid Tom", .hz = 122, .decay = 0.15f, .sweep = 1.4f, .bend = 0.022f, .noise = 0.15f, .hush = 0.02f, .low = 2200, .click = 0.3f, .drive = 1},
        {.name = "Open Hat", .noise = 1, .hush = 0.15f, .low = 7600, .high = 18000, .metal = 0.5f, .ring = 0.14f, .edge = 8600},
        {.name = "Wood", .hz = 1180, .decay = 0.022f, .sweep = 0.5f, .bend = 0.004f, .ratio = 1.8f, .second = 0.4f},
        {.name = "High Tom", .hz = 168, .decay = 0.13f, .sweep = 1.4f, .bend = 0.02f, .noise = 0.15f, .hush = 0.02f, .low = 2500, .click = 0.3f, .drive = 1},
        {.name = "Crash", .noise = 1, .hush = 0.55f, .low = 3400, .high = 18000, .metal = 0.3f, .ring = 0.4f, .edge = 5000},
        {.name = "Shaker", .noise = 1, .hush = 0.045f, .low = 7000, .high = 16000},
        {.name = "Ride", .hz = 4100, .decay = 0.12f, .noise = 0.35f, .hush = 0.3f, .low = 7000, .metal = 0.9f, .ring = 0.34f, .edge = 5200}}}},
    // Modern: a long distorted bass kick, a hard clap and very short hats
    {1.9f, 0, 0, 20000, {{
        {.name = "Bass Kick", .hz = 43.65f, .decay = 0.4f, .sweep = 3.2f, .bend = 0.014f, .hold = 0.3f, .click = 0.4f, .drive = 2.6f},
        {.name = "Rim", .hz = 1980, .decay = 0.009f, .ratio = 0.42f, .second = 0.9f, .click = 0.5f, .drive = 1.5f},
        {.name = "Snare", .hz = 222, .decay = 0.06f, .sweep = 0.9f, .bend = 0.008f, .noise = 1, .hush = 0.1f, .low = 1500, .high = 17000, .click = 0.4f, .drive = 1.4f},
        {.name = "Clap", .noise = 1, .hush = 0.15f, .low = 950, .high = 9000, .claps = true, .drive = 1.8f},
        {.name = "Roll Snare", .hz = 310, .decay = 0.035f, .sweep = 0.6f, .bend = 0.007f, .noise = 0.9f, .hush = 0.045f, .low = 2400, .high = 17000, .drive = 1},
        {.name = "Low Tom", .hz = 73.4f, .decay = 0.3f, .sweep = 1, .bend = 0.02f, .drive = 1.6f},
        {.name = "Closed Hat", .noise = 0.9f, .hush = 0.011f, .low = 9500, .high = 19000, .metal = 0.6f, .ring = 0.012f, .edge = 9800},
        {.name = "Floor Tom", .hz = 58.3f, .decay = 0.32f, .sweep = 1, .bend = 0.02f, .drive = 1.6f},
        {.name = "Pedal Hat", .noise = 0.9f, .hush = 0.028f, .low = 8500, .high = 19000, .metal = 0.6f, .ring = 0.03f, .edge = 9000},
        {.name = "Mid Tom", .hz = 98, .decay = 0.26f, .sweep = 1, .bend = 0.02f, .drive = 1.6f},
        {.name = "Open Hat", .noise = 0.9f, .hush = 0.13f, .low = 8800, .high = 19000, .metal = 0.6f, .ring = 0.12f, .edge = 9200},
        {.name = "Water Drop", .hz = 640, .decay = 0.06f, .sweep = -0.45f, .bend = 0.03f},
        {.name = "High Tom", .hz = 131, .decay = 0.22f, .sweep = 1, .bend = 0.018f, .drive = 1.6f},
        {.name = "Crash", .noise = 1, .hush = 0.5f, .low = 5000, .high = 19000, .metal = 0.4f, .ring = 0.4f, .edge = 7000},
        {.name = "Glass", .hz = 2794, .decay = 0.09f, .ratio = 2.42f, .second = 0.5f},
        {.name = "Ride", .noise = 0.5f, .hush = 0.16f, .low = 9000, .metal = 1, .ring = 0.26f, .edge = 7200}}}},
    // Modern: overdriven for hard techno, with rumble below the kick
    {0.83f, 0, 0, 18000, {{
        {.name = "Kick", .hz = 46, .decay = 0.2f, .sweep = 6.5f, .bend = 0.024f, .hold = 0.05f, .noise = 0.5f, .hush = 0.16f, .low = 35, .high = 110, .click = 0.7f, .drive = 7},
        {.name = "Rim", .hz = 610, .decay = 0.018f, .ratio = 2.71f, .second = 1, .noise = 0.3f, .hush = 0.012f, .low = 2000, .drive = 5},
        {.name = "Snare", .hz = 170, .decay = 0.08f, .sweep = 1.2f, .bend = 0.012f, .noise = 1, .hush = 0.14f, .low = 700, .high = 13000, .drive = 4},
        {.name = "Clap", .noise = 1, .hush = 0.16f, .low = 800, .high = 7000, .claps = true, .drive = 4},
        {.name = "Noise Snare", .noise = 1, .hush = 0.09f, .low = 1800, .high = 9000, .metal = 0.4f, .ring = 0.06f, .edge = 2500, .drive = 3},
        {.name = "Low Tom", .hz = 78, .decay = 0.2f, .sweep = 2, .bend = 0.03f, .drive = 4},
        {.name = "Closed Hat", .noise = 0.8f, .hush = 0.03f, .low = 6200, .metal = 0.9f, .ring = 0.026f, .edge = 6800, .drive = 2},
        {.name = "Floor Tom", .hz = 60, .decay = 0.24f, .sweep = 2, .bend = 0.035f, .drive = 4},
        {.name = "Pedal Hat", .noise = 0.7f, .hush = 0.06f, .low = 5600, .metal = 1, .ring = 0.05f, .edge = 6000, .drive = 2},
        {.name = "Mid Tom", .hz = 110, .decay = 0.18f, .sweep = 2, .bend = 0.028f, .drive = 4},
        {.name = "Open Hat", .noise = 0.8f, .hush = 0.2f, .low = 6000, .metal = 0.9f, .ring = 0.19f, .edge = 6400, .drive = 2},
        {.name = "Anvil", .hz = 940, .decay = 0.13f, .ratio = 1.47f, .second = 0.9f, .metal = 0.4f, .ring = 0.08f, .edge = 3000, .drive = 3},
        {.name = "High Tom", .hz = 152, .decay = 0.16f, .sweep = 2, .bend = 0.025f, .drive = 4},
        {.name = "Crash", .noise = 1, .hush = 0.5f, .low = 3000, .metal = 0.8f, .ring = 0.5f, .edge = 3800, .drive = 2},
        {.name = "Laser", .hz = 420, .decay = 0.09f, .sweep = 9, .bend = 0.03f, .drive = 2},
        {.name = "Ride", .noise = 0.3f, .hush = 0.3f, .low = 5500, .metal = 1, .ring = 0.42f, .edge = 4200, .drive = 2.5f}}}},
    // Modern: dusty and soft, as if taken from an old tape
    {0.9f, 46, 17000, 5200, {{
        {.name = "Kick", .hz = 57, .decay = 0.12f, .sweep = 0.9f, .bend = 0.018f, .hold = 0.02f, .noise = 0.12f, .hush = 0.02f, .low = 300, .high = 2500, .drive = 1.4f},
        {.name = "Rim", .hz = 1150, .decay = 0.014f, .ratio = 0.41f, .second = 0.7f, .noise = 0.2f, .hush = 0.02f, .low = 800, .high = 4500},
        {.name = "Snare", .hz = 176, .decay = 0.08f, .sweep = 0.3f, .bend = 0.015f, .ratio = 1.63f, .second = 0.5f, .noise = 0.7f, .hush = 0.12f, .low = 400, .high = 4800, .drive = 1.5f},
        {.name = "Clap", .noise = 1, .hush = 0.1f, .low = 600, .high = 3200, .claps = true, .drive = 1},
        {.name = "Finger Snap", .hz = 1750, .decay = 0.02f, .noise = 0.8f, .hush = 0.03f, .low = 1200, .high = 3800, .claps = true},
        {.name = "Low Tom", .hz = 90, .decay = 0.18f, .sweep = 0.4f, .bend = 0.04f, .noise = 0.1f, .hush = 0.04f, .low = 200, .high = 2500, .drive = 1.2f},
        {.name = "Closed Hat", .noise = 0.8f, .hush = 0.028f, .low = 3600, .metal = 0.5f, .ring = 0.024f, .edge = 4200},
        {.name = "Floor Tom", .hz = 68, .decay = 0.22f, .sweep = 0.4f, .bend = 0.045f, .noise = 0.1f, .hush = 0.04f, .low = 200, .high = 2200, .drive = 1.2f},
        {.name = "Pedal Hat", .noise = 0.8f, .hush = 0.05f, .low = 3000, .metal = 0.5f, .ring = 0.04f, .edge = 3800},
        {.name = "Mid Tom", .hz = 121, .decay = 0.16f, .sweep = 0.4f, .bend = 0.035f, .noise = 0.1f, .hush = 0.04f, .low = 250, .high = 2800, .drive = 1.2f},
        {.name = "Open Hat", .noise = 0.8f, .hush = 0.16f, .low = 3400, .metal = 0.5f, .ring = 0.15f, .edge = 4000},
        {.name = "Kalimba", .hz = 523.25f, .decay = 0.16f, .ratio = 5.4f, .second = 0.15f, .noise = 0.08f, .hush = 0.01f, .low = 600},
        {.name = "High Tom", .hz = 162, .decay = 0.14f, .sweep = 0.4f, .bend = 0.03f, .noise = 0.1f, .hush = 0.04f, .low = 300, .high = 3000, .drive = 1.2f},
        {.name = "Crash", .noise = 1, .hush = 0.45f, .low = 2200, .metal = 0.4f, .ring = 0.35f, .edge = 3000},
        {.name = "Shaker", .noise = 1, .hush = 0.04f, .low = 3200},
        {.name = "Ride", .hz = 2600, .decay = 0.2f, .noise = 0.3f, .hush = 0.25f, .low = 3000, .metal = 0.7f, .ring = 0.3f, .edge = 3200}}}},
}};

struct Band {  // two poles
    float a = 0, b = 0, g, high = 0;
    explicit Band(float hz) : g(std::tan(tau * 0.5f * std::min(hz, 21000.f) / 48000)) {}
    float low(float x) {
        constexpr float damping = 1.414f;
        const float band = (a + g * (x - b)) / (1 + g * (g + damping)), deep = b + g * band;
        a = 2 * band - a;
        b = 2 * deep - b;
        high = x - deep - damping * band;
        return deep;
    }
};

inline SamplePtr drum(int machine, int pad) {
    const auto& m = all[size_t(machine)];
    const auto& h = m.hits[size_t(pad)];
    constexpr float rate = 48000, squares[6] = {205.3f, 304.4f, 369.6f, 522.7f, 540, 800};
    const float longest = std::max({h.hz > 0 ? h.hold + 6.2f * h.decay : 0, h.noise > 0 ? 6.2f * h.hush + (h.claps ? 0.03f : 0) : 0, h.metal > 0 ? 6.2f * h.ring : 0});
    auto s = std::make_shared<Sample>();
    s->name = h.name;
    s->rate = 48000;
    s->data.setSize(1, int(rate * std::clamp(longest, 0.06f, 3.f)));
    auto* p = s->data.getWritePointer(0);
    const int size = s->size();
    Random random{uint32_t(7919 + 977 * machine + 31 * pad)};
    Band floor(h.low), ceiling(h.high), edge(h.edge), edge2(h.edge), roof(m.roof);
    float phase = 0, second = 0, ring[6]{};
    const auto turn = [](float& at, float hz) { at += hz / rate; at -= std::floor(at); return std::sin(tau * at); };
    for (int i = 0; i < size; ++i) {
        const float t = float(i) / rate;
        float x = h.click * std::exp(-t * 1500) * std::cos(tau * 1200 * t);
        if (h.hz > 0) {
            const float hz = h.hz * (1 + h.sweep * std::exp(-t / h.bend)), env = std::exp(-std::max(0.f, t - h.hold) / h.decay);
            x += turn(phase, hz) * env;
            if (h.second > 0) x += h.second * turn(second, hz * h.ratio) * env * std::exp(-0.5f * t / h.decay);
        }
        if (h.noise > 0) {
            floor.low(random.bipolar());
            float env = std::exp(-t / h.hush);
            if (h.claps) {
                env = t >= 0.03f ? std::exp(-(t - 0.03f) / h.hush) : 0;
                for (float at : {0.f, 0.011f, 0.021f}) if (t >= at) env += std::exp(-(t - at) * 260);
            }
            x += 1.3f * h.noise * ceiling.low(floor.high) * env;
        }
        if (h.metal > 0) {
            float sum = 0;
            for (int k = h.bell ? 4 : 0; k < 6; ++k) { turn(ring[k], squares[k] * m.metal); sum += ring[k] < 0.5f ? 1.f : -1.f; }
            edge.low(sum);
            edge2.low(edge.high);
            x += (h.bell ? 0.5f : 0.45f) * h.metal * edge2.high * std::exp(-t / h.ring);
        }
        p[i] = x * (1 + h.drive) / (1 + h.drive * std::abs(x)) * std::min(1.f, float(size - i) / 240);
    }
    const auto normalise = [&](float to) { s->data.applyGain(to / std::max(0.01f, s->data.getMagnitude(0, size))); };
    normalise(1);
    float held = 0, due = 1;
    for (int i = 0; i < size; ++i) {
        if (m.clock > 0) {
            if ((due += m.clock / rate) >= 1) due -= 1, held = std::round(p[i] * m.steps) / m.steps;
            p[i] = held;
        }
        p[i] = roof.low(p[i]);
    }
    const bool cymbal = pad == 6 || pad == 8 || pad == 10 || pad == 13 || pad == 15;
    normalise(pad == 0 ? 0.95f : cymbal ? 0.55f : 0.8f);
    return s;
}
}
