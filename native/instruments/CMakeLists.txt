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
function(sound_instrument target product code category)
    juce_add_plugin(${target}
        PRODUCT_NAME "${product}" COMPANY_NAME "Tapemouth" BUNDLE_ID org.tapemouth.${target}
        PLUGIN_MANUFACTURER_CODE Tmth PLUGIN_CODE ${code}
        FORMATS VST3 IS_SYNTH TRUE NEEDS_MIDI_INPUT TRUE VST3_CATEGORIES Instrument ${category}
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

sound_instrument(euclidean-drone "Euclidean Drone" Eudr Synth)
sound_instrument(vault-resonance "Vault Resonance" Vars Synth)
sound_instrument(material-resonator "Material Resonator" Mtre Synth)
sound_instrument(slice-sampler "Slice Sampler" Slsp Sampler)

# Each instrument without a host: cmake --build ... --target instruments-check, then run the programs.
add_custom_target(instruments-check)
foreach(target euclidean-drone vault-resonance material-resonator slice-sampler)
    add_executable(${target}-check EXCLUDE_FROM_ALL check.cpp)
    target_link_libraries(${target}-check PRIVATE ${target} instrument-runtime)
    set_target_properties(${target}-check PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/checks/$<0:>")
    add_dependencies(instruments-check ${target}-check)
endforeach()
