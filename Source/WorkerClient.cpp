#include "WorkerClient.h"
#include "BackendLocator.h"
#include "Theme.h"

#if JUCE_MAC || JUCE_LINUX
 #include <sys/socket.h>
 #include <sys/stat.h>
#endif

namespace
{
    constexpr int startTimeoutMs = 30000;
    constexpr int protocolVersion = 1;
    constexpr size_t maxLineBytes = 1 << 20; // backend/server.py の MAX_LINE_BYTES と同じ

    /** 相手が終了したソケットに書いても、SIGPIPE で DAW ごと落ちないようにして送る。 */
    bool sendAll (juce::StreamingSocket& socket, const char* data, int size)
    {
        while (size > 0)
        {
           #if JUCE_LINUX
            const auto n = (int) ::send (socket.getRawSocketHandle(), data, (size_t) size, MSG_NOSIGNAL);
           #else
            const auto n = socket.write (data, size); // macOS は接続時に SO_NOSIGPIPE を設定済み
           #endif

            if (n <= 0)
                return false;

            data += n;
            size -= n;
        }

        return true;
    }
}

juce::Result WorkerClient::start (const juce::File& instanceFolder, const std::function<bool()>& shouldAbort)
{
    stop();

    const auto backend = BackendLocator::find();
    if (backend.command.isEmpty())
        return juce::Result::fail (backend.error);

    sessionFolder = instanceFolder.getChildFile ("session_" + juce::Uuid().toString());
    if (const auto created = sessionFolder.createDirectory(); created.failed())
        return juce::Result::fail (ja ("一時フォルダーを作成できませんでした: ") + created.getErrorMessage());

   #if JUCE_MAC || JUCE_LINUX
    ::chmod (instanceFolder.getFullPathName().toRawUTF8(), S_IRWXU);
   #endif

    auto command = backend.command;
    command.addArray ({ "--session-dir", sessionFolder.getFullPathName(), "--instance-dir", instanceFolder.getFullPathName() });

    process = std::make_unique<juce::ChildProcess>();
    if (! process->start (command, 0))
    {
        stop();
        return juce::Result::fail (ja ("解析プロセスを起動できませんでした: ") + command[0]);
    }

    const auto handshake = sessionFolder.getChildFile ("worker.json");
    const auto deadline = juce::Time::getMillisecondCounter() + (juce::uint32) startTimeoutMs;

    while (! handshake.existsAsFile())
    {
        juce::String error;

        if (shouldAbort())
            error = ja ("起動を中止しました。");
        else if (! process->isRunning())
            error = ja ("解析プロセスがすぐに終了しました。Python環境を確認してください。");
        else if ((juce::int32) (deadline - juce::Time::getMillisecondCounter()) <= 0)
            error = ja ("解析プロセスの起動がタイムアウトしました。");

        if (error.isNotEmpty())
        {
            stop();
            return juce::Result::fail (error);
        }

        juce::Thread::sleep (20);
    }

    const auto info = juce::JSON::parse (handshake);
    socket = std::make_unique<juce::StreamingSocket>();
    auto connected = socket->connect ("127.0.0.1", (int) info["port"], 3000);

   #if JUCE_MAC
    const int on = 1;
    connected = connected && ::setsockopt (socket->getRawSocketHandle(), SOL_SOCKET, SO_NOSIGPIPE, &on, sizeof (on)) == 0;
   #endif

    if (! connected)
    {
        // SO_NOSIGPIPE が設定できていない可能性がある。stop() が終了指示を送らないよう、先に閉じる
        socket.reset();
        stop();
        return juce::Result::fail (ja ("解析プロセスに接続できませんでした。"));
    }

    auto hello = std::make_unique<juce::DynamicObject>();
    hello->setProperty ("type", "hello");
    hello->setProperty ("token", info["token"]);

    juce::var reply;
    if (! send (juce::var (hello.release())) || read (reply, 5000) != ReadStatus::message)
    {
        stop();
        return juce::Result::fail (ja ("解析プロセスに接続できませんでした。"));
    }

    if ((int) reply["protocol"] != protocolVersion)
    {
        stop();
        return juce::Result::fail (ja ("プラグインと backend フォルダーのバージョンが合っていません。両方を同じ配布物から入れ直してください。"));
    }

    return juce::Result::ok();
}

void WorkerClient::stop()
{
    if (socket != nullptr)
    {
        auto message = std::make_unique<juce::DynamicObject>();
        message->setProperty ("type", "shutdown");
        send (juce::var (message.release()));
    }

    if (process != nullptr)
    {
        // 自分で後片付けして終わるのを少し待ち、終わらなければ強制終了する
        if (socket == nullptr || ! process->waitForProcessToFinish (1500))
        {
            process->kill();
            process->waitForProcessToFinish (1000);
        }
        process.reset();
    }

    socket.reset();
    received.reset();

    if (sessionFolder != juce::File())
        sessionFolder.deleteRecursively();
    sessionFolder = juce::File();
}

bool WorkerClient::send (const juce::var& message)
{
    if (socket == nullptr)
        return false;

    // juce::JSON は ASCII 以外を \uXXXX にするので、日本語のパスもそのまま渡せる
    const auto line = juce::JSON::toString (message, true) + "\n";
    return sendAll (*socket, line.toRawUTF8(), (int) line.getNumBytesAsUTF8());
}

WorkerClient::ReadStatus WorkerClient::read (juce::var& message, int timeoutMs)
{
    if (socket == nullptr)
        return ReadStatus::disconnected;

    const auto deadline = juce::Time::getMillisecondCounter() + (juce::uint32) timeoutMs;

    for (;;)
    {
        const auto* data = static_cast<const char*> (received.getData());

        for (size_t i = 0; i < received.getSize(); ++i)
        {
            if (data[i] == '\n')
            {
                message = juce::JSON::parse (juce::String::fromUTF8 (data, (int) i));
                received.removeSection (0, i + 1);
                return ReadStatus::message;
            }
        }

        // 改行のないデータが続く相手とは通信を続けられないので、切断として扱う
        if (received.getSize() > maxLineBytes)
            return ReadStatus::disconnected;

        const auto remaining = (int) (deadline - juce::Time::getMillisecondCounter());
        const auto ready = socket->waitUntilReady (true, juce::jmax (0, remaining));

        if (ready == 0)
            return ReadStatus::timeout;

        char buffer[8192];
        const auto n = ready < 0 ? -1 : socket->read (buffer, (int) sizeof (buffer), false);

        if (n <= 0)
            return ReadStatus::disconnected;

        received.append (buffer, (size_t) n);
    }
}
