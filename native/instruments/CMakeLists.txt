# Build the JUCE modules once. Each VST3 links them statically and has its own factory and class ID.
add_library(instrument-runtime STATIC instrument.cpp editor.cpp)
# Hidden as in every JUCE plug-in: Linux would otherwise share JUCE's inline statics between the instruments of one host.
set_target_properties(instrument-runtime PROPERTIES POSITION_INDEPENDENT_CODE ON
    C_VISIBILITY_PRESET hidden CXX_VISIBILITY_PRESET hidden VISIBILITY_INLINES_HIDDEN ON)
target_link_libraries(instrument-runtime PRIVATE juce::juce_audio_plugin_client juce::juce_audio_formats
    juce::juce_recommended_config_flags)
target_compile_definitions(instrument-runtime PUBLIC JUCE_WEB_BROWSER=0 JUCE_USE_CURL=0
    JUCE_VST3_CAN_REPLACE_VST2=0 JUCE_USE_OGGVORBIS=0 JUCE_USE_MP3AUDIOFORMAT=0)
target_include_directories(instrument-runtime INTERFACE $<TARGET_PROPERTY:instrument-runtime,INCLUDE_DIRECTORIES>)
target_compile_definitions(instrument-runtime INTERFACE $<TARGET_PROPERTY:instrument-runtime,COMPILE_DEFINITIONS>)
if(MSVC)
    target_compile_options(instrument-runtime PRIVATE /MP6)
endif()

add_custom_target(instruments)
function(tapemouth_plugin target product code synth midi categories)
    juce_add_plugin(${target}
        PRODUCT_NAME "${product}" COMPANY_NAME "Tapemouth" BUNDLE_ID org.tapemouth.${target}
        PLUGIN_MANUFACTURER_CODE Tmth PLUGIN_CODE ${code}
        FORMATS VST3 IS_SYNTH ${synth} NEEDS_MIDI_INPUT ${midi} VST3_CATEGORIES ${categories}
        COPY_PLUGIN_AFTER_BUILD TRUE VST3_COPY_DIR "${CMAKE_BINARY_DIR}/VST3")
    target_sources(${target} PRIVATE ${target}.cpp)
    # juce_add_plugin links this source-only module into every shared-code target.
    # The runtime already provides it. Leave the format-specific VST3 wrapper intact.
    get_target_property(libs ${target} LINK_LIBRARIES)
    list(REMOVE_ITEM libs juce::juce_audio_plugin_client)
    set_property(TARGET ${target} PROPERTY LINK_LIBRARIES "${libs}")
    target_link_libraries(${target} PRIVATE instrument-runtime juce::juce_recommended_config_flags)
    add_dependencies(instruments ${target}_VST3)
endfunction()

tapemouth_plugin(euclidean-drone "Euclidean Drone" Eudr TRUE TRUE "Instrument;Synth")
tapemouth_plugin(vault-resonance "Vault Resonance" Vars TRUE TRUE "Instrument;Synth")
tapemouth_plugin(material-resonator "Material Resonator" Mtre TRUE TRUE "Instrument;Synth")
tapemouth_plugin(slice-sampler "Slice Sampler" Slsp TRUE TRUE "Instrument;Sampler")
tapemouth_plugin(vintage-keys "Vintage Keys" Vnky TRUE TRUE "Instrument;Piano")
tapemouth_plugin(drum-synth "Drum Synth" Drsy TRUE TRUE "Instrument;Drum")
tapemouth_plugin(fm-six "FM Six" Fmsx TRUE TRUE "Instrument;Synth")
target_sources(fm-six PRIVATE fm-six-sounds.cpp)
tapemouth_plugin(analog-five "Analog Five" Anfv TRUE TRUE "Instrument;Synth")
target_sources(analog-five PRIVATE analog-five-sounds.cpp)
tapemouth_plugin(voice-tuner "Voice Tuner" Vctn FALSE TRUE "Fx;Pitch Shift")
tapemouth_plugin(chord-vocoder "Chord Vocoder" Chvc FALSE TRUE "Fx;Filter")
tapemouth_plugin(beat-bender "Beat Bender" Bbnd FALSE TRUE "Fx;Delay")
tapemouth_plugin(resonance-tamer "Resonance Tamer" Rstm FALSE FALSE "Fx;EQ")
tapemouth_plugin(audio-repair "Audio Repair" Adrp FALSE FALSE "Fx;Restoration")
tapemouth_plugin(track-unmasker "Track Unmasker" Trum FALSE FALSE "Fx;Dynamics")
tapemouth_plugin(vocal-rider "Vocal Rider" Vcrd FALSE FALSE "Fx;Dynamics")
tapemouth_plugin(mastering-assistant "Mastering Assistant" Msas FALSE FALSE "Fx;Mastering")
tapemouth_plugin(phase-align "Phase Align" Phal FALSE FALSE "Fx;Tools")
tapemouth_plugin(motion-fx "Motion FX" Mofx FALSE FALSE "Fx;Modulation")
tapemouth_plugin(script-fx "Script FX" Scfx FALSE FALSE "Fx;Tools")
tapemouth_plugin(linear-eq "Linear EQ" Lneq FALSE FALSE "Fx;EQ")
tapemouth_plugin(master-limiter "Master Limiter" Mslm FALSE FALSE "Fx;Mastering")
tapemouth_plugin(multi-dynamics "Multi Dynamics" Mldy FALSE FALSE "Fx;Dynamics")
tapemouth_plugin(stereo-field "Stereo Field" Stfd FALSE FALSE "Fx;Spatial")
tapemouth_plugin(colour-drive "Colour Drive" Cldr FALSE FALSE "Fx;Distortion")
tapemouth_plugin(low-and-air "Low and Air" Lwar FALSE FALSE "Fx;EQ")
tapemouth_plugin(stompboxes "Stompboxes" Stmp FALSE TRUE "Fx;Distortion")
tapemouth_plugin(tap-delay "Tap Delay" Tpdl FALSE FALSE "Fx;Delay")
tapemouth_plugin(ensemble-fx "Ensemble" Ensb FALSE FALSE "Fx;Modulation")
tapemouth_plugin(ring-shifter "Ring Shifter" Rgsh FALSE FALSE "Fx;Modulation")

# Each plug-in without a host: cmake --build ... --target instruments-check, then run the programs.
add_custom_target(instruments-check)
function(plugin_check source)
    foreach(target ${ARGN})
        add_executable(${target}-check EXCLUDE_FROM_ALL ${source})
        target_link_libraries(${target}-check PRIVATE ${target} instrument-runtime)
        set_target_properties(${target}-check PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/checks/$<0:>")
        add_dependencies(instruments-check ${target}-check)
    endforeach()
endfunction()
plugin_check(check.cpp euclidean-drone vault-resonance material-resonator slice-sampler vintage-keys drum-synth fm-six analog-five)
plugin_check(effect-check.cpp voice-tuner chord-vocoder beat-bender resonance-tamer track-unmasker audio-repair vocal-rider mastering-assistant phase-align motion-fx script-fx
    linear-eq master-limiter multi-dynamics stereo-field
    colour-drive low-and-air stompboxes tap-delay ensemble-fx ring-shifter)
