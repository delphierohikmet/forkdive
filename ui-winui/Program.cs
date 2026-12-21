using Microsoft.UI.Dispatching;
using Microsoft.UI.Xaml;

namespace ForkdiveUI;

public static class Program
{
    // Held for the whole process lifetime: a second launch sees it owned and exits at once.
    static nint _instanceMutex;
    /// <summary>Signalled by a second launch so the running bar shows itself.</summary>
    public static nint WakeEvent { get; private set; }

    [STAThread]
    static int Main(string[] args)
    {
        string suffix = Environment.GetEnvironmentVariable("FORKDIVE_PIPE") ?? "";
        _instanceMutex = Native.CreateMutex(0, false, @"Local\ForkdiveUiSingleInstance" + suffix);
        WakeEvent = Native.CreateEvent(0, false, false, @"Local\ForkdiveUiWakeEvent" + suffix);
        uint wait = _instanceMutex == 0 ? 0xFFFFFFFF : Native.WaitForSingleObject(_instanceMutex, 0);
        if (wait != 0 && wait != 0x80) // not WAIT_OBJECT_0 / WAIT_ABANDONED: already running, wake it
        {
            if (WakeEvent != 0) Native.SetEvent(WakeEvent);
            return 0;
        }

        WinRT.ComWrappersSupport.InitializeComWrappers();
        Application.Start(p =>
        {
            var context = new DispatcherQueueSynchronizationContext(DispatcherQueue.GetForCurrentThread());
            SynchronizationContext.SetSynchronizationContext(context);
            _ = new App();
        });
        return 0;
    }
}
