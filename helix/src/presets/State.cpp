#include "State.h"
#include <charconv>

namespace helix {
static juce::String text(float v) {
    char buf[48];
    auto end = std::to_chars(buf, buf + sizeof(buf), v).ptr;
    return juce::String(buf, static_cast<size_t>(end - buf));
}
static juce::XmlElement element(const Genome& g) {
    juce::XmlElement xml("Helix");
    xml.setAttribute("version", 2);
    xml.setAttribute("seed", juce::String(g.seed));
    xml.setAttribute("parentA", juce::String(g.parentA));
    xml.setAttribute("parentB", juce::String(g.parentB));
    xml.setAttribute("profile", g.profile);
    xml.setAttribute("locks", juce::String(g.locks.to_string()));
    for (size_t i = 0; i < total; ++i) xml.setAttribute(params[i].id, text(g.values[i]));
    return xml;
}
static juce::String flat(const juce::XmlElement& xml) {
    return xml.toString(juce::XmlElement::TextFormat().singleLine().withoutHeader());
}
juce::String encode(const Genome& g) { return flat(element(g)); }

// One genome in one attribute: seed parentA parentB profile locks values...
static juce::String packed(const Genome& g) {
    juce::StringArray parts{juce::String(g.seed), juce::String(g.parentA), juce::String(g.parentB), juce::String(g.profile),
                            juce::String(g.locks.to_string())};
    for (float v : g.values) parts.add(text(v));
    return parts.joinIntoString(" ");
}
juce::String encode(const Genome& g, const Session& session) {
    auto xml = element(g);
    xml.setAttribute("sync", session.sync ? 1 : 0);
    xml.setAttribute("amount", text(session.amount));
    if (session.donor) xml.setAttribute("donor", packed(*session.donor));
    const auto& morph=session.morph;
    xml.setAttribute("morphOn",morph.enabled ? 1 : 0);
    xml.setAttribute("morphX",text(morph.x));
    xml.setAttribute("morphY",text(morph.y));
    xml.setAttribute("morphMotion",text(morph.motion));
    for (size_t j=0;j<morph.corners.size();++j)
        if (morph.corners[j]) xml.setAttribute("corner"+juce::String(int(j)),packed(*morph.corners[j]));
    for (size_t i = 0; i < std::min(kFavourites, session.favourites.size()); ++i)
        xml.setAttribute("favourite" + juce::String(static_cast<int>(i)), packed(session.favourites[i]));
    return flat(xml);
}

template<class T>
static bool number(const juce::String& text, T& out) {
    const auto* begin = text.toRawUTF8();
    const auto* end = begin + text.getNumBytesAsUTF8();
    auto result = std::from_chars(begin, end, out);
    return result.ec == std::errc{} && result.ptr == end;
}

std::optional<Genome> decode(const void* data, int bytes) {
    if (!data || bytes <= 0 || bytes > 65536) return {};
    auto raw = static_cast<const char*>(data);
    // Flat ASCII only. Do not pass DTDs or references to an XML parser.
    for (int i = 0; i < bytes; ++i)
        if (raw[i] < 1 || raw[i] == '&' || raw[i] == '!' || (i != 0 && raw[i] == '<')) return {};
    auto xml = juce::parseXML(juce::String::fromUTF8(raw, bytes));
    if (!xml || !xml->hasTagName("Helix")) return {};
    int version = -1;
    auto g = initial();
    if (!number(xml->getStringAttribute("version"), version) || version < 0 || version > 2
        || !number(xml->getStringAttribute("seed"), g.seed)) return {};
    // v0 contains the first 64 genes, without modifiers, ancestry or locks. v1 knows the same genes. Later ones keep their neutral value.
    const auto known = static_cast<size_t>(version < 2 ? firstGenes : count);
    if (version > 0) {
        auto bits = xml->getStringAttribute("locks");
        if (bits.length() != static_cast<int>(known) || !bits.containsOnly("01")) return {};
        g.locks = Locks(bits.toStdString());
        if (!number(xml->getStringAttribute("parentA"), g.parentA)
            || !number(xml->getStringAttribute("parentB"), g.parentB)
            || !number(xml->getStringAttribute("profile"), g.profile)
            || g.profile < 0 || g.profile >= static_cast<int>(profiles.size())) return {};
    }
    for (size_t i = 0; i < (version == 0 ? known : total); ++i) {
        if (i >= known && i < count) continue;
        float& x = g.values[i];
        if (!number(xml->getStringAttribute(params[i].id), x) || !std::isfinite(x) || x < 0 || x > 1)
            return {};
    }
    return g;
}

static std::optional<Genome> unpacked(const juce::String& s) {
    const auto parts = juce::StringArray::fromTokens(s, " ", "");
    auto g = initial();
    const bool first = parts.size() == static_cast<int>(5 + firstGenes + macroCount);  // before version 2
    const auto known = static_cast<size_t>(first ? firstGenes : count);
    if ((!first && parts.size() != static_cast<int>(5 + total)) || !number(parts[0], g.seed) || !number(parts[1], g.parentA)
        || !number(parts[2], g.parentB) || !number(parts[3], g.profile) || g.profile < 0 || g.profile >= static_cast<int>(profiles.size())
        || parts[4].length() != static_cast<int>(known) || !parts[4].containsOnly("01")) return {};
    g.locks = Locks(parts[4].toStdString());
    for (size_t i = 0; i < known + macroCount; ++i) {
        float& x = g.values[i < known ? i : i - known + count];
        if (!number(parts[static_cast<int>(5 + i)], x) || !std::isfinite(x) || x < 0 || x > 1) return {};
    }
    return g;
}
Session decodeSession(const void* data, int bytes) {
    Session session;
    const auto xml = juce::parseXML(juce::String::fromUTF8(static_cast<const char*>(data), bytes));
    if (!xml) return session;
    session.sync = xml->getIntAttribute("sync") == 1;
    if (float amount = 0; number(xml->getStringAttribute("amount"), amount)) session.amount = unit(amount, session.amount);
    session.donor = unpacked(xml->getStringAttribute("donor"));
    auto& morph=session.morph;
    for (size_t j=0;j<morph.corners.size();++j)
        morph.corners[j]=unpacked(xml->getStringAttribute("corner"+juce::String(int(j))));
    auto readUnit=[&](const char* id) {
        float x=0;
        return number(xml->getStringAttribute(id),x) ? unit(x,0) : 0.f;
    };
    morph.x=readUnit("morphX");
    morph.y=readUnit("morphY");
    morph.motion=readUnit("morphMotion");
    // Keep host automation even if no secondary source has been assigned yet.
    // Both the DSP and the preset exporter fall back to A in that case.
    morph.enabled=xml->getIntAttribute("morphOn")==1;
    for (size_t i = 0; i < kFavourites; ++i)
        if (auto g = unpacked(xml->getStringAttribute("favourite" + juce::String(static_cast<int>(i))))) session.favourites.push_back(*g);
    return session;
}
}
