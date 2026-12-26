#include "BackendLocator.h"
#include "Theme.h"

#if JUCE_MAC
 #include <sys/sysctl.h>
#endif

namespace BackendLocator
{
namespace
{
   #if JUCE_WINDOWS
    const char* const workerPath = "pythoscope-worker/pythoscope-worker.exe";
    const char* const venvPython = ".venv/Scripts/python.exe";
   #else
    const char* const workerPath = "pythoscope-worker/pythoscope-worker";
    const char* const venvPython = ".venv/bin/python";
   #endif

   #if JUCE_MAC
    /** Mac 本体の CPU。DAW が Rosetta 2 で動いていても Apple Silicon なら arm64 を返す。 */
    const char* getMacCpu()
    {
        int isArm = 0;
        auto size = sizeof (isArm);
        return sysctlbyname ("hw.optional.arm64", &isArm, &size, nullptr, 0) == 0 && isArm != 0 ? "arm64" : "x86_64";
    }
   #endif

    juce::File getFrozenWorker (const juce::File& backend)
    {
       #if JUCE_MAC
        // 配布版は両方の CPU 用を arm64 / x86_64 フォルダーに分けて入れている
        if (const auto worker = backend.getChildFile (getMacCpu()).getChildFile (workerPath); worker.existsAsFile())
            return worker;
       #endif
        return backend.getChildFile (workerPath);
    }

    bool isBackendFolder (const juce::File& folder)
    {
        return getFrozenWorker (folder).existsAsFile()
            || (folder.getChildFile ("server.py").existsAsFile()
                && folder.getChildFile ("diagnostics/rules.json").existsAsFile());
    }

    juce::File fromAbsolutePath (const juce::String& path)
    {
        return juce::File::isAbsolutePath (path) ? juce::File (path) : juce::File();
    }

    juce::File findNextToPlugin()
    {
        // macOS / Windows / Linux でバンドル内の階層が違うため、上へたどって探す
        auto folder = juce::File::getSpecialLocation (juce::File::currentExecutableFile).getParentDirectory();

        for (int level = 0; level < 8; ++level)
        {
            for (const auto* name : { "Resources/backend", "backend" })
                if (isBackendFolder (folder.getChildFile (name)))
                    return folder.getChildFile (name);

            const auto parent = folder.getParentDirectory();
            if (parent == folder)
                break;
            folder = parent;
        }

        return {};
    }
}

juce::File getUserDataFolder()
{
    auto folder = juce::File::getSpecialLocation (juce::File::userApplicationDataDirectory);
   #if JUCE_MAC
    folder = folder.getChildFile ("Application Support");
   #endif
    return folder.getChildFile ("K-Pytho Scope");
}

Backend find()
{
    const auto settings = juce::JSON::parse (getUserDataFolder().getChildFile ("settings.json"));

    juce::File backend;
    for (const auto& candidate : { fromAbsolutePath (juce::SystemStats::getEnvironmentVariable ("PYTHOSCOPE_BACKEND", {})),
                                   fromAbsolutePath (settings["backend_path"].toString()),
                                   findNextToPlugin(),
                                   getUserDataFolder().getChildFile ("backend") })
    {
        if (candidate != juce::File() && isBackendFolder (candidate))
        {
            backend = candidate;
            break;
        }
    }

    if (backend == juce::File())
        return { {}, ja ("解析プログラムが見つかりません。K-Pytho Scope.vst3 を入れ直してください。") };

    juce::StringArray options;
    if (const auto ffmpeg = fromAbsolutePath (settings["ffmpeg_dir"].toString()); ffmpeg != juce::File())
        options.addArray ({ "--ffmpeg-dir", ffmpeg.getFullPathName() });

    const auto withOptions = [&options] (juce::StringArray command)
    {
        command.addArray (options);
        return Backend { command, {} };
    };

    if (const auto worker = getFrozenWorker (backend); worker.existsAsFile())
        return withOptions ({ worker.getFullPathName() });

    for (const auto& python : { fromAbsolutePath (juce::SystemStats::getEnvironmentVariable ("PYTHOSCOPE_PYTHON", {})),
                                fromAbsolutePath (settings["python_path"].toString()),
                                backend.getChildFile (venvPython) })
    {
        // -E: DAW が設定した PYTHONHOME などの影響を受けない / -B: プラグインのフォルダーに .pyc を書かない
        if (python.existsAsFile())
            return withOptions ({ python.getFullPathName(), "-E", "-B", backend.getChildFile ("server.py").getFullPathName() });
    }

    return { {}, ja ("Python環境が準備されていません。scripts フォルダーの setup_backend を実行してください。") };
}
}
