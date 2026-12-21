using System.Runtime.InteropServices;
using Microsoft.UI.Composition;
using Microsoft.UI.Composition.SystemBackdrops;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Media;

namespace ForkdiveUI;

/// <summary>Acrylic that stays glassy while another window has focus. The stock backdrop turns into a flat
/// colour as soon as its window is inactive, which is how the bar spends most of its life.</summary>
public sealed partial class LiveAcrylic : SystemBackdrop
{
    DesktopAcrylicController? _controller;
    readonly SystemBackdropConfiguration _config = new() { IsInputActive = true };

    protected override void OnTargetConnected(ICompositionSupportsSystemBackdrop target, XamlRoot root)
    {
        base.OnTargetConnected(target, root);
        SetTheme(root);
        _controller ??= new DesktopAcrylicController();
        _controller.SetSystemBackdropConfiguration(_config);
        _controller.AddSystemBackdropTarget(target);
    }

    protected override void OnDefaultSystemBackdropConfigurationChanged(ICompositionSupportsSystemBackdrop target, XamlRoot root) => SetTheme(root);

    void SetTheme(XamlRoot root) => _config.Theme = root.Content is FrameworkElement { ActualTheme: ElementTheme.Light }
        ? SystemBackdropTheme.Light : SystemBackdropTheme.Dark;

    protected override void OnTargetDisconnected(ICompositionSupportsSystemBackdrop target)
    {
        base.OnTargetDisconnected(target);
        _controller?.RemoveSystemBackdropTarget(target);
        _controller?.Dispose();
        _controller = null;
    }
}

/// <summary>Makes the window itself see-through, so rounded content decides its shape.</summary>
public sealed partial class ClearBackdrop : SystemBackdrop
{
    static Windows.UI.Composition.Compositor? _compositor;
    static nint _queue;

    [StructLayout(LayoutKind.Sequential)]
    struct QueueOptions { public int Size, ThreadType, Apartment; }

    [LibraryImport("CoreMessaging.dll")]
    private static partial int CreateDispatcherQueueController(QueueOptions options, out nint controller);

    protected override void OnTargetConnected(ICompositionSupportsSystemBackdrop target, XamlRoot root)
    {
        if (_compositor is null)
        {
            if (Windows.System.DispatcherQueue.GetForCurrentThread() is null)
                Marshal.ThrowExceptionForHR(CreateDispatcherQueueController(
                    new QueueOptions { Size = Marshal.SizeOf<QueueOptions>(), ThreadType = 2, Apartment = 2 }, out _queue));
            _compositor = new Windows.UI.Composition.Compositor();
        }
        target.SystemBackdrop = _compositor.CreateColorBrush(Windows.UI.Color.FromArgb(0, 0, 0, 0));
    }

    protected override void OnTargetDisconnected(ICompositionSupportsSystemBackdrop target) => target.SystemBackdrop = null;
}
