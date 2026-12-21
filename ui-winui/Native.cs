using System.Runtime.InteropServices;

namespace ForkdiveUI;

static partial class Native
{
    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static partial bool SetWindowDisplayAffinity(nint hwnd, uint affinity);

    [LibraryImport("dwmapi.dll")]
    public static partial int DwmSetWindowAttribute(nint hwnd, int attr, ref int value, int size);

    [LibraryImport("user32.dll", EntryPoint = "GetWindowLongPtrW")]
    public static partial nint GetWindowLongPtr(nint hwnd, int index);

    [LibraryImport("user32.dll", EntryPoint = "SetWindowLongPtrW")]
    public static partial nint SetWindowLongPtr(nint hwnd, int index, nint value);

    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static partial bool SetForegroundWindow(nint hwnd);

    [LibraryImport("user32.dll")]
    public static partial uint GetDpiForWindow(nint hwnd);

    [LibraryImport("user32.dll", EntryPoint = "SystemParametersInfoW")]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static partial bool SystemParametersInfo(uint action, uint param, ref Rect rect, uint winIni);

    [LibraryImport("kernel32.dll", EntryPoint = "CreateMutexW", StringMarshalling = StringMarshalling.Utf16)]
    public static partial nint CreateMutex(nint attributes, [MarshalAs(UnmanagedType.Bool)] bool initialOwner, string name);

    [LibraryImport("kernel32.dll", EntryPoint = "CreateEventW", StringMarshalling = StringMarshalling.Utf16)]
    public static partial nint CreateEvent(nint attributes, [MarshalAs(UnmanagedType.Bool)] bool manualReset,
        [MarshalAs(UnmanagedType.Bool)] bool initialState, string name);

    [LibraryImport("kernel32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static partial bool SetEvent(nint handle);

    [LibraryImport("kernel32.dll")]
    public static partial uint WaitForSingleObject(nint handle, uint milliseconds);

    [LibraryImport("user32.dll")] [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool SetWindowPos(nint hwnd, nint after, int x, int y, int w, int h, uint flags);

    [LibraryImport("user32.dll")]
    public static partial nint GetForegroundWindow();

    [LibraryImport("user32.dll")]
    public static partial uint GetWindowThreadProcessId(nint hwnd, out uint pid);

    [LibraryImport("gdi32.dll")] private static partial nint CreateRectRgn(int l, int t, int r, int b);
    [LibraryImport("gdi32.dll")] [return: MarshalAs(UnmanagedType.Bool)] private static partial bool DeleteObject(nint o);
    [LibraryImport("gdi32.dll")] private static partial nint GetStockObject(int i);
    [LibraryImport("user32.dll")] [return: MarshalAs(UnmanagedType.Bool)] private static partial bool GetClientRect(nint hwnd, out Rect r);
    [LibraryImport("user32.dll")] private static partial int FillRect(nint dc, ref Rect r, nint brush);
    [LibraryImport("dwmapi.dll")] private static partial int DwmEnableBlurBehindWindow(nint hwnd, ref BlurBehind b);
    [LibraryImport("comctl32.dll")] private static partial nint DefSubclassProc(nint hwnd, uint msg, nint w, nint l);
    [LibraryImport("comctl32.dll")] [return: MarshalAs(UnmanagedType.Bool)]
    private static unsafe partial bool SetWindowSubclass(nint hwnd, delegate* unmanaged<nint, uint, nint, nint, nuint, nuint, nint> proc, nuint id, nuint data);

    [StructLayout(LayoutKind.Sequential)]
    struct BlurBehind { public uint Flags; public int Enable; public nint Region; public int Maximized; }

    /// <summary>Owns the window's edges: no system frame (the presenter keeps putting WS_DLGFRAME back), and a clear
    /// background. Black with zero alpha is "clear" to DWM; the default white erase would show as a solid box.</summary>
    [UnmanagedCallersOnly]
    static unsafe nint Edges(nint hwnd, uint msg, nint w, nint l, nuint id, nuint data)
    {
        switch (msg)
        {
            case 0x007C when w == -16: // WM_STYLECHANGING, GWL_STYLE: strip caption and sizing frame from the new style
                nint done = DefSubclassProc(hwnd, msg, w, l);
                ((uint*)l)[1] &= ~0x00C40000u;
                return done;
            case 0x0083: // WM_NCCALCSIZE: the client area is the whole window
                return 0;
            case 0x0014 when GetClientRect(hwnd, out var r): // WM_ERASEBKGND
                FillRect(w, ref r, GetStockObject(4)); // BLACK_BRUSH
                return 1;
            default:
                return DefSubclassProc(hwnd, msg, w, l);
        }
    }

    /// <summary>Puts the window above every normal window without activating it. NOOWNERZORDER matters: without it the
    /// text field's IME windows make Windows silently ignore the request.</summary>
    public static void KeepOnTop(nint hwnd) => SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0213);

    /// <summary>The window the user was in, or 0 when it is one of ours.</summary>
    public static nint OtherForeground()
    {
        var h = GetForegroundWindow();
        if (h == 0) return 0;
        GetWindowThreadProcessId(h, out var pid);
        return pid == Environment.ProcessId ? 0 : h;
    }

    [StructLayout(LayoutKind.Sequential)]
    public struct Rect { public int Left, Top, Right, Bottom; }

    const int GWL_EXSTYLE = -20;
    const nint WS_EX_TOOLWINDOW = 0x80, WS_EX_APPWINDOW = 0x40000, WS_EX_NOACTIVATE = 0x08000000;

    /// <summary>Keeps the window out of the taskbar and Alt+Tab, rounds its corners and hides it from screen capture,
    /// so the model never sees Forkdive's own interface.</summary>
    public static unsafe void StyleOverlay(nint hwnd, bool noActivate = false)
    {
        var ex = GetWindowLongPtr(hwnd, GWL_EXSTYLE);
        ex = (ex | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW;
        if (noActivate) ex |= WS_EX_NOACTIVATE;
        SetWindowLongPtr(hwnd, GWL_EXSTYLE, ex);
        int square = 1; // DWMWCP_DONOTROUND: the content draws its own 18 DIP corners
        DwmSetWindowAttribute(hwnd, 33, ref square, sizeof(int));
        int none = unchecked((int)0xFFFFFFFE); // DWMWA_COLOR_NONE: no system border
        DwmSetWindowAttribute(hwnd, 34, ref none, sizeof(int));
        // An empty blur region lets the desktop show through every pixel the content leaves clear.
        nint region = CreateRectRgn(-2, -2, -1, -1);
        var blur = new BlurBehind { Flags = 3, Enable = 1, Region = region };
        DwmEnableBlurBehindWindow(hwnd, ref blur);
        DeleteObject(region);
        SetWindowSubclass(hwnd, &Edges, 1, 0);
        SetWindowLongPtr(hwnd, -16, GetWindowLongPtr(hwnd, -16));
        SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0037); // FRAMECHANGED | NOACTIVATE | NOZORDER | NOMOVE | NOSIZE
        if (Environment.GetEnvironmentVariable("FORKDIVE_SHOW_IN_CAPTURE") != "1")
            SetWindowDisplayAffinity(hwnd, 0x11); // WDA_EXCLUDEFROMCAPTURE
    }

    /// <summary>Work area (screen minus taskbar) of the primary monitor in physical pixels.</summary>
    public static Rect WorkArea()
    {
        var r = new Rect();
        SystemParametersInfo(0x0030, 0, ref r, 0); // SPI_GETWORKAREA
        return r;
    }
}
