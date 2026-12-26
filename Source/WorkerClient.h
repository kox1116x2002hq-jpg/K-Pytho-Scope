#pragma once

#include <juce_core/juce_core.h>
#include <functional>

/** Python ワーカープロセスの起動・通信・終了。1 つのスレッドからだけ使う。 */
class WorkerClient
{
public:
    enum class ReadStatus { message, timeout, disconnected };

    WorkerClient() = default;
    ~WorkerClient() { stop(); }

    /** shouldAbort が true を返すと、起動待ちをやめて失敗を返す。 */
    juce::Result start (const juce::File& instanceFolder, const std::function<bool()>& shouldAbort);
    void stop();

    bool isConnected() const { return socket != nullptr; }
    bool isProcessRunning() const { return process != nullptr && process->isRunning(); }

    bool send (const juce::var& message);
    ReadStatus read (juce::var& message, int timeoutMs);

private:
    std::unique_ptr<juce::ChildProcess> process;
    std::unique_ptr<juce::StreamingSocket> socket;
    juce::File sessionFolder;
    juce::MemoryBlock received;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (WorkerClient)
};
