cmake_minimum_required(VERSION 3.22)

# 同梱する解析プログラム（SciPy など）が必要とする最低バージョンに合わせている
set(CMAKE_OSX_DEPLOYMENT_TARGET "12.3" CACHE STRING "")
# Apple Silicon / Intel の両方で動く Universal Binary。片方だけなら -DCMAKE_OSX_ARCHITECTURES=arm64
set(CMAKE_OSX_ARCHITECTURES "arm64;x86_64" CACHE STRING "")
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>" CACHE STRING "")

project(PythoScope VERSION 1.0.0 LANGUAGES C CXX)
if(APPLE)
    enable_language(OBJC OBJCXX)
endif()

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# ---- メーカー名と ID -------------------------------------------------------------
# 公開後に変えると DAW から別のプラグインとして扱われ、保存済みのプロジェクトから外れる。
set(PYTHOSCOPE_COMPANY_NAME      "K-Pytho Scope"         CACHE STRING "メーカー名")
set(PYTHOSCOPE_BUNDLE_ID         "io.github.kox1116x2002hq-jpg.k-pytho-scope" CACHE STRING "バンドルID")
set(PYTHOSCOPE_MANUFACTURER_CODE "Pyso"                  CACHE STRING "4文字のメーカーコード")
set(PYTHOSCOPE_PLUGIN_CODE       "Pysc"                  CACHE STRING "4文字のプラグインコード")
# ----------------------------------------------------------------------------------

option(PYTHOSCOPE_BUILD_TESTS "結合テストをビルドする" ON)
set(PYTHOSCOPE_JUCE_DIR "" CACHE PATH "手元の JUCE を使う場合のフォルダー（空なら自動取得）")

if(PYTHOSCOPE_JUCE_DIR)
    add_subdirectory("${PYTHOSCOPE_JUCE_DIR}" JUCE EXCLUDE_FROM_ALL)
else()
    include(FetchContent)
    FetchContent_Declare(JUCE
        GIT_REPOSITORY https://github.com/juce-framework/JUCE.git
        GIT_TAG 9.0.7
        GIT_SHALLOW TRUE)
    FetchContent_MakeAvailable(JUCE)
endif()

juce_add_plugin(PythoScope
    COMPANY_NAME "${PYTHOSCOPE_COMPANY_NAME}"
    BUNDLE_ID "${PYTHOSCOPE_BUNDLE_ID}"
    PLUGIN_MANUFACTURER_CODE ${PYTHOSCOPE_MANUFACTURER_CODE}
    PLUGIN_CODE ${PYTHOSCOPE_PLUGIN_CODE}
    PRODUCT_NAME "K-Pytho Scope"
    FORMATS VST3 Standalone
    VST3_CATEGORIES Fx Analyzer
    IS_SYNTH FALSE
    NEEDS_MIDI_INPUT FALSE
    NEEDS_MIDI_OUTPUT FALSE
    MICROPHONE_PERMISSION_ENABLED TRUE
    MICROPHONE_PERMISSION_TEXT "入力した音声を解析するためにマイクを使用します。"
    COPY_PLUGIN_AFTER_BUILD FALSE)

set(PYTHOSCOPE_SOURCES
    Source/AnalysisEngine.cpp
    Source/BackendLocator.cpp
    Source/CaptureManager.cpp
    Source/PluginEditor.cpp
    Source/PluginProcessor.cpp
    Source/Widgets.cpp
    Source/WorkerClient.cpp)

set(PYTHOSCOPE_DEFINITIONS
    JUCE_WEB_BROWSER=0
    JUCE_USE_CURL=0
    JUCE_VST3_CAN_REPLACE_VST2=0
    PYTHOSCOPE_VERSION="${PROJECT_VERSION}")

juce_add_binary_data(PythoScopeAssets SOURCES packaging/VST_Compatible_Logo.png)

target_sources(PythoScope PRIVATE ${PYTHOSCOPE_SOURCES})
target_compile_definitions(PythoScope PUBLIC ${PYTHOSCOPE_DEFINITIONS})
target_compile_options(PythoScope PRIVATE $<$<CXX_COMPILER_ID:MSVC>:/utf-8>)
target_link_libraries(PythoScope
    PRIVATE juce::juce_audio_utils PythoScopeAssets
    PUBLIC juce::juce_recommended_config_flags juce::juce_recommended_warning_flags)

if(PYTHOSCOPE_BUILD_TESTS)
    enable_testing()
    juce_add_console_app(PythoScopeTests PRODUCT_NAME "PythoScopeTests")
    target_sources(PythoScopeTests PRIVATE tests/IntegrationTests.cpp ${PYTHOSCOPE_SOURCES})
    target_include_directories(PythoScopeTests PRIVATE Source)
    target_compile_definitions(PythoScopeTests PRIVATE ${PYTHOSCOPE_DEFINITIONS} JUCE_MODAL_LOOPS_PERMITTED=1)
    target_compile_options(PythoScopeTests PRIVATE $<$<CXX_COMPILER_ID:MSVC>:/utf-8>)
    target_link_libraries(PythoScopeTests PRIVATE juce::juce_audio_utils PythoScopeAssets
        juce::juce_recommended_config_flags juce::juce_recommended_warning_flags)
    add_test(NAME integration COMMAND PythoScopeTests)
    set_tests_properties(integration PROPERTIES ENVIRONMENT "PYTHOSCOPE_BACKEND=${CMAKE_CURRENT_SOURCE_DIR}/backend")
endif()
