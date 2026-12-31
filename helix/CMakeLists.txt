cmake_minimum_required(VERSION 3.22)
project(Helix VERSION 0.1.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
set(JUCE_SOURCE "${CMAKE_CURRENT_SOURCE_DIR}/../external/JUCE" CACHE PATH "JUCE checkout")
if(NOT EXISTS "${JUCE_SOURCE}/CMakeLists.txt")
    message(FATAL_ERROR "Run git submodule update --init external/JUCE at the repository root")
endif()
if(NOT TARGET juce::juce_core)
    add_subdirectory("${JUCE_SOURCE}" JUCE EXCLUDE_FROM_ALL)
endif()
set(HELIX_COPY COPY_PLUGIN_AFTER_BUILD FALSE)
if(HELIX_VST3_DIR) # Tapemouth collects its instruments in one folder
    set(HELIX_COPY COPY_PLUGIN_AFTER_BUILD TRUE VST3_COPY_DIR "${HELIX_VST3_DIR}")
endif()

add_library(helix-core STATIC src/audio/Synth.cpp src/genetics/Genome.cpp src/genetics/Factory.cpp src/genetics/Evolution.cpp src/genetics/Growth.cpp)
find_package(Threads REQUIRED)
target_link_libraries(helix-core PUBLIC Threads::Threads)
target_include_directories(helix-core PUBLIC src)
set_target_properties(helix-core PROPERTIES POSITION_INDEPENDENT_CODE ON) # linked into the VST3 on Linux
if(MSVC)
    target_compile_options(helix-core PRIVATE /W4 /fp:precise)
else()
    target_compile_options(helix-core PRIVATE -Wall -Wextra -Wpedantic)
endif()

juce_add_plugin(Helix
    PRODUCT_NAME "HELIX" COMPANY_NAME "Tapemouth"
    BUNDLE_ID org.tapemouth.helix
    PLUGIN_MANUFACTURER_CODE Tmth PLUGIN_CODE HlxA
    FORMATS VST3 Standalone
    IS_SYNTH TRUE NEEDS_MIDI_INPUT TRUE NEEDS_MIDI_OUTPUT FALSE
    VST3_CATEGORIES Instrument Synth
    ${HELIX_COPY})
target_sources(Helix PRIVATE src/plugin/Processor.cpp src/plugin/Text.cpp src/ui/Editor.cpp src/presets/State.cpp)
target_compile_definitions(Helix PUBLIC
    JUCE_WEB_BROWSER=0 JUCE_USE_CURL=0 JUCE_ASIO=0 JUCE_VST3_CAN_REPLACE_VST2=0
    JUCE_USE_FLAC=0 JUCE_USE_OGGVORBIS=0 JUCE_USE_MP3AUDIOFORMAT=0)
target_link_libraries(Helix PRIVATE helix-core juce::juce_audio_utils juce::juce_recommended_config_flags)
if(MSVC)
    target_compile_options(Helix PRIVATE /MP6 /utf-8)
endif()

include(CTest)
if(BUILD_TESTING)
    add_executable(helix-check tests/Checks.cpp)
    target_link_libraries(helix-check PRIVATE helix-core Helix)
    target_include_directories(helix-check PRIVATE "${JUCE_SOURCE}/modules")
    target_compile_definitions(helix-check PRIVATE JUCE_GLOBAL_MODULE_SETTINGS_INCLUDED=1)
    add_test(NAME instrument COMMAND helix-check)
    add_test(NAME fuzz COMMAND helix-check --fuzz)
endif()
