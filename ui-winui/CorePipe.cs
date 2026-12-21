using System.Diagnostics;
using System.IO.Pipes;
using System.Text;

namespace ForkdiveUI;

/// <summary>
/// Client of the core's named pipe <c>\\.\pipe\ForkdiveCore</c>. Connects (starting the Python core when it
/// is not running), reads JSON lines on a background task and reconnects when the core restarts.
/// </summary>
public sealed class CorePipe : IDisposable
{
    // FORKDIVE_PIPE lets a test run beside a real Forkdive without touching it.
    static readonly string PipeName = Environment.GetEnvironmentVariable("FORKDIVE_PIPE") is { Length: > 0 } p ? p : "ForkdiveCore";
    readonly CancellationTokenSource _stop = new();
    readonly object _gate = new();
    NamedPipeClientStream? _pipe;

    public event Action<CoreEvent>? Received;
    /// <summary>Raised with true when connected, false when the connection is lost.</summary>
    public event Action<bool>? ConnectionChanged;

    public void Start() => _ = Task.Run(() => RunAsync(_stop.Token));

    public void Send(string line)
    {
        NamedPipeClientStream? pipe;
        lock (_gate) pipe = _pipe;
        if (pipe is not { IsConnected: true }) return;
        try
        {
            var bytes = Encoding.UTF8.GetBytes(line);
            lock (_gate) { pipe.Write(bytes, 0, bytes.Length); pipe.Flush(); }
        }
        catch (IOException) { }
        catch (ObjectDisposedException) { }
    }

    async Task RunAsync(CancellationToken ct)
    {
        bool spawned = false;
        while (!ct.IsCancellationRequested)
        {
            var pipe = await ConnectAsync(ct);
            if (pipe is null)
            {
                if (!spawned && Environment.GetEnvironmentVariable("FORKDIVE_NO_SPAWN") != "1")
                {
                    spawned = true;
                    SpawnCore();
                    pipe = await RetryAsync(100, TimeSpan.FromMilliseconds(100), ct);
                }
                if (pipe is null)
                {
                    try { await Task.Delay(1000, ct); } catch (OperationCanceledException) { return; }
                    continue;
                }
            }
            lock (_gate) _pipe = pipe;
            ConnectionChanged?.Invoke(true);
            await ReadLoopAsync(pipe, ct);
            lock (_gate) { _pipe = null; }
            pipe.Dispose();
            ConnectionChanged?.Invoke(false);
            spawned = false;
            try { await Task.Delay(300, ct); } catch (OperationCanceledException) { return; }
        }
    }

    static async Task<NamedPipeClientStream?> ConnectAsync(CancellationToken ct)
    {
        var pipe = new NamedPipeClientStream(".", PipeName, PipeDirection.InOut, PipeOptions.Asynchronous);
        try
        {
            await pipe.ConnectAsync(150, ct);
            return pipe;
        }
        catch (Exception e) when (e is TimeoutException or IOException or UnauthorizedAccessException)
        {
            pipe.Dispose();
            return null;
        }
        catch (OperationCanceledException)
        {
            pipe.Dispose();
            return null;
        }
    }

    static async Task<NamedPipeClientStream?> RetryAsync(int attempts, TimeSpan gap, CancellationToken ct)
    {
        for (int i = 0; i < attempts && !ct.IsCancellationRequested; i++)
        {
            var pipe = await ConnectAsync(ct);
            if (pipe is not null) return pipe;
            try { await Task.Delay(gap, ct); } catch (OperationCanceledException) { return null; }
        }
        return null;
    }

    async Task ReadLoopAsync(NamedPipeClientStream pipe, CancellationToken ct)
    {
        var buffer = new byte[64 * 1024];
        var pending = new List<byte>();
        try
        {
            while (!ct.IsCancellationRequested)
            {
                int n = await pipe.ReadAsync(buffer, ct);
                if (n <= 0) return;
                for (int i = 0; i < n; i++)
                {
                    if (buffer[i] != (byte)'\n') { pending.Add(buffer[i]); continue; }
                    var line = Encoding.UTF8.GetString(pending.ToArray()).TrimEnd('\r');
                    pending.Clear();
                    if (Protocol.Parse(line) is { } ev) Received?.Invoke(ev);
                }
            }
        }
        catch (Exception e) when (e is IOException or OperationCanceledException or ObjectDisposedException) { }
    }

    static void SpawnCore()
    {
        // Installed layout: <root>\ui\forkdive-ui.exe next to <root>\core\forkdive-core.exe.
        var packaged = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "core", "forkdive-core.exe"));
        if (File.Exists(packaged)) { Launch(packaged, "--core"); return; }
        // From source: <root>\forkdive.py; python.txt names the interpreter.
        var root = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, ".."));
        if (!File.Exists(Path.Combine(root, "forkdive.py")))
            root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "FreefallTerra");
        var script = Path.Combine(root, "forkdive.py");
        var named = Path.Combine(root, "python.txt");
        Launch(File.Exists(named) ? File.ReadAllText(named).Trim() : @"C:\Python314\pythonw.exe", "-B", script, "--core");
    }

    static void Launch(string exe, params string[] args)
    {
        try
        {
            Process.Start(new ProcessStartInfo(exe, args)
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                WorkingDirectory = Path.GetDirectoryName(exe)!,
            });
        }
        catch (Exception e) when (e is System.ComponentModel.Win32Exception or InvalidOperationException or IOException) { }
    }

    public void Dispose()
    {
        _stop.Cancel();
        lock (_gate) { _pipe?.Dispose(); _pipe = null; }
    }
}
