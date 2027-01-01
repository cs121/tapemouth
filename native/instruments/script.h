// A small language for sound: one line per value, worked out for every sample.
// It is translated once into a list of steps. Running them needs no memory, no lock and no file.
#pragma once
#include "instrument.h"
#include <map>

namespace tapemouth::script {

enum class Op : uint8_t { copy, add, sub, mul, div, mod, pow_, neg, less, more, atMost, atLeast, same, other, both, either, no, pick,
    sin_, cos_, tan_, tanh_, exp_, log_, sqrt_, abs_, floor_, sign_, db_, min_, max_, clamp_, mix_, noise, phase, osc, hold, smooth, low, high, band, env, delay };
struct Step { Op op; uint16_t to = 0, a = 0, b = 0, c = 0, state = 0; };

// Values with a fixed place, before those of the script.
enum Fixed { left, right, dialA, dialB, dialC, dialD, seconds, beat, tempo, rate_, pi_, fixed };

struct Program final : Bank::Prepared {
    static constexpr int mostSteps = 400, mostValues = 300, mostDelays = 8;
    static constexpr float longest = 2;  // seconds of one delay
    std::vector<Step> steps;
    std::vector<float> start, value;
    struct State { float a = 0, b = 0; double p = 0; };
    std::vector<State> states;
    std::vector<std::vector<float>> lines;
    std::vector<int> heads;
    std::array<juce::String, 4> names;
    juce::String problem;
    int line = 0;  // of the problem, from 1
    Random random;
    bool broke = false;

    void reset() {
        value = start;
        std::fill(states.begin(), states.end(), State{});
        for (auto& l : lines) std::fill(l.begin(), l.end(), 0.f);
        std::fill(heads.begin(), heads.end(), 0);
        random.seed = 4711;
    }
    // Two-pole filter, the same as in every analogue synthesiser of the textbook.
    static float filter(State& s, float x, float hz, float q, float rate, Op kind) {
        const float g = std::tan(tau / 2 * std::clamp(hz, 5.f, 0.45f * rate) / rate), k = 1 / std::clamp(q, 0.3f, 40.f);
        const float h = (x - (k + g) * s.a - s.b) / (1 + g * (g + k)), m = g * h + s.a, l = g * m + s.b;
        s.a = 2 * m - s.a, s.b = 2 * l - s.b;
        return kind == Op::low ? l : kind == Op::high ? h : k * m;
    }
    void run(float rate) {
        float* v = value.data();
        for (const auto& s : steps) {
            const float a = v[s.a], b = v[s.b], c = v[s.c];
            float y = 0;
            switch (s.op) {
                case Op::copy: y = a; break;
                case Op::add: y = a + b; break;
                case Op::sub: y = a - b; break;
                case Op::mul: y = a * b; break;
                case Op::div: y = b != 0 ? a / b : 0; break;
                case Op::mod: y = b != 0 ? a - b * std::floor(a / b) : 0; break;
                case Op::pow_: y = std::pow(std::abs(a), b) * (a < 0 && std::fmod(b, 2.f) != 0 ? -1.f : 1.f); break;
                case Op::neg: y = -a; break;
                case Op::less: y = a < b ? 1.f : 0.f; break;
                case Op::more: y = a > b ? 1.f : 0.f; break;
                case Op::atMost: y = a <= b ? 1.f : 0.f; break;
                case Op::atLeast: y = a >= b ? 1.f : 0.f; break;
                case Op::same: y = a == b ? 1.f : 0.f; break;
                case Op::other: y = a != b ? 1.f : 0.f; break;
                case Op::both: y = a != 0 && b != 0 ? 1.f : 0.f; break;
                case Op::either: y = a != 0 || b != 0 ? 1.f : 0.f; break;
                case Op::no: y = a == 0 ? 1.f : 0.f; break;
                case Op::pick: y = a != 0 ? b : c; break;
                case Op::sin_: y = std::sin(a); break;
                case Op::cos_: y = std::cos(a); break;
                case Op::tan_: y = std::tan(a); break;
                case Op::tanh_: y = std::tanh(a); break;
                case Op::exp_: y = std::exp(std::min(a, 60.f)); break;
                case Op::log_: y = std::log(std::max(a, 1.e-20f)); break;
                case Op::sqrt_: y = std::sqrt(std::max(a, 0.f)); break;
                case Op::abs_: y = std::abs(a); break;
                case Op::floor_: y = std::floor(a); break;
                case Op::sign_: y = a > 0 ? 1.f : a < 0 ? -1.f : 0.f; break;
                case Op::db_: y = std::exp(std::clamp(a, -200.f, 100.f) * 0.115129255f); break;
                case Op::min_: y = std::min(a, b); break;
                case Op::max_: y = std::max(a, b); break;
                case Op::clamp_: y = std::min(std::max(a, b), c); break;
                case Op::mix_: y = a + c * (b - a); break;
                case Op::noise: y = random.bipolar(); break;
                case Op::phase: case Op::osc: {
                    auto& z = states[s.state];
                    y = s.op == Op::phase ? float(z.p) : std::sin(tau * float(z.p));
                    z.p += double(std::clamp(a, -0.5f * rate, 0.5f * rate) / rate), z.p -= std::floor(z.p);
                    break;
                }
                case Op::hold: {
                    auto& z = states[s.state];
                    if (z.p <= 0) z.a = a, z.p += 1;
                    z.p -= double(std::clamp(b, 0.f, rate) / rate);
                    y = z.a;
                    break;
                }
                case Op::smooth: { auto& z = states[s.state]; y = z.a += (1 - std::exp(-1 / (std::max(b, 1.e-5f) * rate))) * (a - z.a); break; }
                case Op::env: { auto& z = states[s.state]; const float x = std::abs(a); y = z.a += (1 - std::exp(-1 / (std::max(x > z.a ? b : c, 1.e-5f) * rate))) * (x - z.a); break; }
                case Op::low: case Op::high: case Op::band: y = filter(states[s.state], a, b, s.c ? c : 0.7071f, rate, s.op); break;
                case Op::delay: {
                    auto& z = lines[s.state];
                    auto& h = heads[s.state];
                    const int n = int(z.size());
                    const float back = std::clamp(b * rate, 1.f, float(n) - 3), t = back - std::floor(back);
                    const int i = h - int(back);
                    y = z[size_t((i + n) % n)] + t * (z[size_t((i - 1 + n) % n)] - z[size_t((i + n) % n)]);
                    z[size_t(h)] = std::isfinite(a) ? std::clamp(a, -8.f, 8.f) : 0;
                    h = h + 1 < n ? h + 1 : 0;
                    break;
                }
            }
            v[s.to] = y;
        }
    }
    Stereo next(Stereo in, float rate) {
        value[left] = in.left, value[right] = in.right;
        run(rate);
        const float l = value[left], r = value[right];
        if (!std::isfinite(l) || !std::isfinite(r)) { broke = true; reset(); return {}; }
        return {std::clamp(l, -4.f, 4.f), std::clamp(r, -4.f, 4.f)};
    }
};

class Compiler {
    Program& p;
    juce::String::CharPointerType at;
    std::map<juce::String, uint16_t> names;
    std::map<float, uint16_t> numbers;
    std::vector<juce::String> written;
    int spare = 0, deep = 0;
    struct Wrong { juce::String why; };
    [[noreturn]] static void fail(const juce::String& why) { throw Wrong{why}; }
    void skip() { while (*at == ' ' || *at == '\t') ++at; }
    bool take(const char* sign) {
        skip();
        auto t = at;
        for (const char* s = sign; *s; ++s, ++t) if (*t != juce::juce_wchar(*s)) return false;
        at = t;
        return true;
    }
    void need(const char* sign) { if (!take(sign)) fail("Expected " + juce::String(sign) + (at.isEmpty() ? juce::String(" at the end") : " before " + juce::String(at).substring(0, 12))); }
    uint16_t fresh(float v = 0) {
        if (p.start.size() >= Program::mostValues) fail("The script is too long");
        p.start.push_back(v);
        return uint16_t(p.start.size() - 1);
    }
    uint16_t number(float v) { if (const auto f = numbers.find(v); f != numbers.end()) return f->second; return numbers[v] = fresh(v); }
    uint16_t emit(Op op, uint16_t a = 0, uint16_t b = 0, uint16_t c = 0) {
        if (p.steps.size() >= Program::mostSteps) fail("The script is too long");
        Step s{op, fresh(), a, b, c, 0};
        if (op == Op::delay) {
            if (p.lines.size() >= Program::mostDelays) fail("At most 8 delays");
            s.state = uint16_t(p.lines.size()), p.lines.emplace_back(), p.heads.push_back(0);
        } else if (op >= Op::phase) s.state = uint16_t(p.states.size()), p.states.push_back({});
        p.steps.push_back(s);
        return s.to;
    }
    struct Call { const char* name; Op op; int least, most; };
    static constexpr std::array<Call, 27> calls{{{"sin", Op::sin_, 1, 1}, {"cos", Op::cos_, 1, 1}, {"tan", Op::tan_, 1, 1}, {"tanh", Op::tanh_, 1, 1}, {"exp", Op::exp_, 1, 1}, {"log", Op::log_, 1, 1},
        {"sqrt", Op::sqrt_, 1, 1}, {"abs", Op::abs_, 1, 1}, {"floor", Op::floor_, 1, 1}, {"sign", Op::sign_, 1, 1}, {"db", Op::db_, 1, 1}, {"min", Op::min_, 2, 2}, {"max", Op::max_, 2, 2}, {"pow", Op::pow_, 2, 2},
        {"clamp", Op::clamp_, 3, 3}, {"mix", Op::mix_, 3, 3}, {"if", Op::pick, 3, 3}, {"noise", Op::noise, 0, 0}, {"phase", Op::phase, 1, 1}, {"osc", Op::osc, 1, 1}, {"hold", Op::hold, 2, 2},
        {"smooth", Op::smooth, 2, 2}, {"env", Op::env, 3, 3}, {"low", Op::low, 2, 3}, {"high", Op::high, 2, 3}, {"band", Op::band, 2, 3}, {"delay", Op::delay, 2, 2}}};

    juce::String word() {
        juce::String w;
        while (juce::CharacterFunctions::isLetterOrDigit(*at) || *at == '_') w += *at, ++at;
        return w;
    }
    uint16_t atom() {
        skip();
        const auto c = *at;
        if (juce::CharacterFunctions::isDigit(c) || c == '.') {
            juce::String n;
            while (juce::CharacterFunctions::isDigit(*at) || *at == '.') n += *at, ++at;
            if (n.indexOfChar('.') != n.lastIndexOfChar('.') || n == ".") fail(n + " is not a number");
            return number(n.getFloatValue());
        }
        if (take("(")) { const auto v = expression(); need(")"); return v; }
        if (!juce::CharacterFunctions::isLetter(c) && c != '_') fail(at.isEmpty() ? juce::String("Something is missing at the end") : "Cannot read " + juce::String(at).substring(0, 12));
        const auto name = word();
        if (take("(")) {
            for (const auto& f : calls) if (name == f.name) {
                std::array<uint16_t, 3> arg{};
                int n = 0;
                if (!take(")")) {
                    do { if (n == f.most) fail(name + " takes " + (f.most ? "at most " + juce::String(f.most) : juce::String("no")) + " values"); arg[size_t(n++)] = expression(); } while (take(","));
                    need(")");
                }
                if (n < f.least) fail(name + " needs " + juce::String(f.least) + (f.least == 1 ? " value" : " values"));
                return emit(f.op, arg[0], arg[1], arg[2]);
            }
            fail("Unknown function " + name);
        }
        if (const auto f = names.find(name); f != names.end()) return f->second;
        for (const auto& w : written) if (w == name) return names[name] = fresh();  // set further down: the value of the sample before
        fail("Unknown name " + name);
    }
    uint16_t power() {
        if (++deep > 60) fail("Too many brackets");
        uint16_t v;
        if (take("-")) v = emit(Op::neg, power());
        else if (!isNext("!=") && take("!")) v = emit(Op::no, power());
        else { v = atom(); if (take("^")) v = emit(Op::pow_, v, power()); }
        --deep;
        return v;
    }
    bool isNext(const char* s) { const auto keep = at; const bool yes = take(s); at = keep; return yes; }
    uint16_t product() {
        auto v = power();
        for (;;) {
            if (take("*")) v = emit(Op::mul, v, power());
            else if (take("/")) v = emit(Op::div, v, power());
            else if (take("%")) v = emit(Op::mod, v, power());
            else return v;
        }
    }
    uint16_t sum() {
        auto v = product();
        for (;;) {
            if (take("+")) v = emit(Op::add, v, product());
            else if (take("-")) v = emit(Op::sub, v, product());
            else return v;
        }
    }
    uint16_t comparison() {
        const auto v = sum();
        for (const auto& [sign, op] : {std::pair("<=", Op::atMost), std::pair(">=", Op::atLeast), std::pair("==", Op::same), std::pair("!=", Op::other), std::pair("<", Op::less), std::pair(">", Op::more)})
            if (take(sign)) return emit(op, v, sum());
        return v;
    }
    uint16_t expression() {
        if (++deep > 60) fail("Too many brackets");
        auto v = comparison();
        for (;;) {
            if (take("&&")) v = emit(Op::both, v, comparison());
            else if (take("||")) v = emit(Op::either, v, comparison());
            else break;
        }
        --deep;
        return v;
    }
    static juce::String target(const juce::String& line) {
        const int i = line.indexOfChar('=');
        return i > 0 && line[i + 1] != '=' ? line.substring(0, i).trim() : juce::String();
    }
public:
    Compiler(Program& program, const juce::String& text, float rate) : p(program), at(text.getCharPointer()) {
        p.start.assign(fixed, 0);
        constexpr std::array<const char*, fixed> known{"l", "r", "a", "b", "c", "d", "t", "beat", "bpm", "rate", "pi"};
        for (int i = 0; i < fixed; ++i) names[known[size_t(i)]] = uint16_t(i);
        p.start[rate_] = rate, p.start[pi_] = std::numbers::pi_v<float>;
        auto lines = juce::StringArray::fromLines(text);
        for (auto& line : lines) {
            if (const int i = line.indexOfChar('#'); i >= 0) line = line.substring(0, i);
            line = line.trim();
            written.push_back(target(line));
        }
        try {
            if (text.length() > 20000) fail("The script is too long");
            for (int i = 0; i < lines.size(); ++i) {
                const auto& line = lines[i];
                p.line = i + 1;
                if (line.isEmpty()) continue;
                if (line.length() > 2 && line[1] == ':' && line[0] >= 'a' && line[0] <= 'd') { p.names[size_t(line[0] - 'a')] = line.substring(2).trim().substring(0, 14); continue; }
                const auto name = target(line);
                if (name.isEmpty()) fail("A line reads: name = value");
                if (!name.containsOnly("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_") || juce::CharacterFunctions::isDigit(name[0])) fail(name + " cannot be a name");
                if (const auto f = names.find(name); f != names.end() && f->second > right && f->second < fixed) fail(name + " cannot be changed");
                for (const auto& f : calls) if (name == f.name) fail(name + " is a function");
                at = line.getCharPointer() + (line.indexOfChar('=') + 1);
                const auto v = expression();
                skip();
                if (!at.isEmpty()) fail("Cannot read " + juce::String(at).substring(0, 12));
                const auto f = names.find(name);
                const auto to = f != names.end() ? f->second : (names[name] = fresh());
                if (p.steps.size() >= Program::mostSteps) fail("The script is too long");
                p.steps.push_back({Op::copy, to, v, 0, 0, 0});
            }
            p.line = 0;
            for (auto& l : p.lines) l.assign(size_t(Program::longest * rate) + 4, 0);
        } catch (const Wrong& wrong) {
            p.problem = wrong.why;
            p.steps.clear(), p.states.clear(), p.lines.clear(), p.heads.clear();
        }
        p.reset();
    }
};
} // namespace tapemouth::script
