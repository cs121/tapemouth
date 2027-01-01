cmake_minimum_required(VERSION 3.22)
project(AetherEngine VERSION 2.6.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")

add_subdirectory(../external/JUCE JUCE EXCLUDE_FROM_ALL)
add_subdirectory(instruments)
set(HELIX_VST3_DIR "${CMAKE_BINARY_DIR}/VST3")
add_subdirectory(../helix helix EXCLUDE_FROM_ALL)
add_dependencies(instruments Helix_VST3)

juce_add_console_app(aether-engine PRODUCT_NAME "aether-engine" COMPANY_NAME "Tapemouth" VERSION ${PROJECT_VERSION})
target_sources(aether-engine PRIVATE main.cpp)
target_compile_definitions(aether-engine PRIVATE
    JUCE_WEB_BROWSER=0 JUCE_USE_CURL=0 JUCE_ASIO=$<BOOL:${WIN32}> JUCE_JACK=$<PLATFORM_ID:Linux> JUCE_PLUGINHOST_VST3=1 JUCE_PLUGINHOST_AU=1
    JUCE_APPLICATION_NAME_STRING="Tapemouth" JUCE_APPLICATION_VERSION_STRING="${PROJECT_VERSION}")
target_link_libraries(aether-engine PRIVATE juce::juce_audio_devices juce::juce_audio_processors
    juce::juce_recommended_config_flags juce::juce_recommended_lto_flags juce::juce_recommended_warning_flags)

# Two small plug-ins that tests/test_plugins.py loads: python native/build.py --tests
foreach(kind Gain Tone)
    string(TOLOWER "test-${kind}" target)
    set(instrument FALSE)
    set(code Tgai)
    if(kind STREQUAL "Tone")
        set(instrument TRUE)
        set(code Tton)
    endif()
    juce_add_plugin(${target} PRODUCT_NAME "Test ${kind}" COMPANY_NAME "Tapemouth" FORMATS VST3
        PLUGIN_MANUFACTURER_CODE Aeth PLUGIN_CODE ${code} IS_SYNTH ${instrument} NEEDS_MIDI_INPUT ${instrument}
        COPY_PLUGIN_AFTER_BUILD FALSE)
    target_sources(${target} PRIVATE test_plugin/plugin.cpp)
    target_compile_definitions(${target} PUBLIC TEST_INSTRUMENT=$<BOOL:${instrument}> JUCE_WEB_BROWSER=0 JUCE_USE_CURL=0
        JUCE_VST3_CAN_REPLACE_VST2=0)
    target_link_libraries(${target} PRIVATE juce::juce_audio_processors juce::juce_recommended_config_flags)
endforeach()
