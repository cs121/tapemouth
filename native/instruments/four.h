// Four values at once: the copies of one note that play in unison.
#pragma once
#include <juce_core/juce_core.h>
#include <array>
#include <cmath>
#if JUCE_INTEL
#include <emmintrin.h>
#endif

namespace tapemouth {

#if JUCE_INTEL
struct Four {
    __m128 v = _mm_setzero_ps();
    Four() = default;
    Four(__m128 x) : v(x) {}
    Four(float x) : v(_mm_set1_ps(x)) {}
    static Four load(const float* p) { return _mm_loadu_ps(p); }
    void store(float* p) const { _mm_storeu_ps(p, v); }
    friend Four operator+(Four a, Four b) { return _mm_add_ps(a.v, b.v); }
    friend Four operator-(Four a, Four b) { return _mm_sub_ps(a.v, b.v); }
    friend Four operator*(Four a, Four b) { return _mm_mul_ps(a.v, b.v); }
    friend Four operator/(Four a, Four b) { return _mm_div_ps(a.v, b.v); }
};
inline Four least(Four a, Four b) { return _mm_min_ps(a.v, b.v); }
inline Four most(Four a, Four b) { return _mm_max_ps(a.v, b.v); }
inline Four size(Four a) { return _mm_andnot_ps(_mm_set1_ps(-0.f), a.v); }
inline Four root(Four a) { return _mm_sqrt_ps(a.v); }
inline Four signedLike(Four size_, Four sign) { const auto bit = _mm_set1_ps(-0.f); return _mm_or_ps(_mm_andnot_ps(bit, size_.v), _mm_and_ps(bit, sign.v)); }
inline Four wrapped(Four turns) { return _mm_sub_ps(turns.v, _mm_cvtepi32_ps(_mm_cvtps_epi32(turns.v))); }  // to -0.5 .. 0.5
inline float total(Four a) { const auto b = _mm_add_ps(a.v, _mm_movehl_ps(a.v, a.v)); return _mm_cvtss_f32(_mm_add_ss(b, _mm_shuffle_ps(b, b, 1))); }
// Phases are whole numbers that wrap by themselves, so a long note never drifts.
struct Phases {
    __m128i v = _mm_setzero_si128();
    static Phases load(const uint32_t* p) { Phases x; x.v = _mm_loadu_si128(reinterpret_cast<const __m128i*>(p)); return x; }
    void store(uint32_t* p) const { _mm_storeu_si128(reinterpret_cast<__m128i*>(p), v); }
    Four turns() const { return _mm_mul_ps(_mm_cvtepi32_ps(v), _mm_set1_ps(1.f / 4294967296.f)); }
    void add(Phases step) { v = _mm_add_epi32(v, step.v); }
};
#else
struct Four {
    std::array<float, 4> v{};
    Four() = default;
    Four(float x) { v.fill(x); }
    static Four load(const float* p) { Four a; for (size_t i = 0; i < 4; ++i) a.v[i] = p[i]; return a; }
    void store(float* p) const { for (size_t i = 0; i < 4; ++i) p[i] = v[i]; }
    template<class F> static Four each(const Four& a, const Four& b, F f) { Four c; for (size_t i = 0; i < 4; ++i) c.v[i] = f(a.v[i], b.v[i]); return c; }
    friend Four operator+(Four a, Four b) { return each(a, b, [](float x, float y) { return x + y; }); }
    friend Four operator-(Four a, Four b) { return each(a, b, [](float x, float y) { return x - y; }); }
    friend Four operator*(Four a, Four b) { return each(a, b, [](float x, float y) { return x * y; }); }
    friend Four operator/(Four a, Four b) { return each(a, b, [](float x, float y) { return x / y; }); }
};
inline Four least(Four a, Four b) { return Four::each(a, b, [](float x, float y) { return x < y ? x : y; }); }
inline Four most(Four a, Four b) { return Four::each(a, b, [](float x, float y) { return x > y ? x : y; }); }
inline Four size(Four a) { return Four::each(a, a, [](float x, float) { return std::abs(x); }); }
inline Four root(Four a) { return Four::each(a, a, [](float x, float) { return std::sqrt(x); }); }
inline Four signedLike(Four a, Four sign) { return Four::each(a, sign, [](float x, float y) { return std::copysign(x, y); }); }
inline Four wrapped(Four a) { return Four::each(a, a, [](float x, float) { return x - std::nearbyint(x); }); }
inline float total(Four a) { return a.v[0] + a.v[1] + a.v[2] + a.v[3]; }
struct Phases {
    std::array<uint32_t, 4> v{};
    static Phases load(const uint32_t* p) { Phases x; for (size_t i = 0; i < 4; ++i) x.v[i] = p[i]; return x; }
    void store(uint32_t* p) const { for (size_t i = 0; i < 4; ++i) p[i] = v[i]; }
    Four turns() const { Four a; for (size_t i = 0; i < 4; ++i) a.v[i] = float(int32_t(v[i])) * (1.f / 4294967296.f); return a; }
    void add(Phases step) { for (size_t i = 0; i < 4; ++i) v[i] += step.v[i]; }
};
#endif

// Sine of turns between -0.5 and 0.5, exact to about 24 bits.
inline Four sineOf(Four x) {
    const Four far = size(x), a = least(far, Four(0.5f) - far), z = a * a;
    const Four y = a * (Four(6.2831853f) + z * (Four(-41.3417022f) + z * (Four(81.6052493f) + z * (Four(-76.7058598f) + z * (Four(42.0586939f) + z * Four(-15.0946426f))))));
    return signedLike(most(y, Four(0.f)), x);
}

} // namespace tapemouth
