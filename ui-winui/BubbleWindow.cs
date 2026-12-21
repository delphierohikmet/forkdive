using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Windows.Graphics;

namespace ForkdiveUI;

/// <summary>Acrylic text bubble that sits just above the bar and shows the core's output text.
/// Never takes focus and is excluded from screen capture.</summary>
public sealed class BubbleWindow : Window
{
    const double MaxWidth = 380, Gap = 8;
    readonly nint _hwnd;
    readonly TextBlock _text;
    readonly Grid _root;
    readonly SystemBackdropElement _glass;
    RectInt32 _anchor;
    double _scale = 1;
    bool _visible, _exiting;
    int _hideTicket;

    public BubbleWindow()
    {
        _text = new TextBlock
        {
            TextWrapping = TextWrapping.Wrap,
            FontSize = 13,
            LineHeight = 19,
            MaxWidth = MaxWidth - 28,
            IsTextSelectionEnabled = false,
        };
        _root = new Grid
        {
            Padding = new Thickness(14, 10, 14, 11),
            Opacity = 0,
            OpacityTransition = new ScalarTransition { Duration = TimeSpan.FromMilliseconds(180) },
            Children = { _text },
        };
        _root.Background = (Brush)Application.Current.Resources["FdSurfaceTint"];
        _root.BorderBrush = (Brush)Application.Current.Resources["FdEdge"];
        _root.BorderThickness = new Thickness(1);
        _root.CornerRadius = new CornerRadius(14);
        _glass = new SystemBackdropElement
        {
            CornerRadius = new CornerRadius(14), SystemBackdrop = new LiveAcrylic(), Opacity = 0,
            OpacityTransition = new ScalarTransition { Duration = TimeSpan.FromMilliseconds(180) },
        };
        Content = new Grid { Children = { _glass, _root } };
        SystemBackdrop = new ClearBackdrop();
        _hwnd = WinRT.Interop.WindowNative.GetWindowHandle(this);
        var presenter = OverlappedPresenter.Create();
        presenter.SetBorderAndTitleBar(false, false);
        presenter.IsResizable = false;
        presenter.IsMaximizable = false;
        presenter.IsMinimizable = false;
        presenter.IsAlwaysOnTop = true;
        AppWindow.SetPresenter(presenter);
        AppWindow.IsShownInSwitchers = false;
        AppWindow.Closing += (_, e) => { if (!_exiting) { e.Cancel = true; HideText(); } };
        Native.StyleOverlay(_hwnd, noActivate: true);
    }

    public void PlaceAbove(RectInt32 bar, double scale)
    {
        _anchor = bar;
        _scale = scale;
        if (_visible) Layout();
    }

    void Layout()
    {
        _text.Measure(new Windows.Foundation.Size(MaxWidth - 28, double.PositiveInfinity));
        double w = Math.Min(MaxWidth, _text.DesiredSize.Width + 28 + 2);
        double h = Math.Min(360, _text.DesiredSize.Height + 21 + 2);
        int pw = (int)Math.Ceiling(w * _scale), ph = (int)Math.Ceiling(h * _scale);
        int x = _anchor.X + (_anchor.Width - pw) / 2;
        int y = _anchor.Y - ph - (int)(Gap * _scale);
        AppWindow.MoveAndResize(new RectInt32(x, y, pw, ph));
    }

    public void ShowText(string text)
    {
        _hideTicket++;
        _text.Text = text.Trim();
        _visible = true;
        Layout();
        AppWindow.Show(false);
        _root.Opacity = _glass.Opacity = 1;
    }

    public void HideText()
    {
        if (!_visible) return;
        _visible = false;
        _root.Opacity = _glass.Opacity = 0;
        int ticket = ++_hideTicket;
        DispatcherQueue.TryEnqueue(async () =>
        {
            await Task.Delay(200);
            if (ticket == _hideTicket && !_visible) AppWindow.Hide();
        });
    }

    public void CloseForGood()
    {
        _exiting = true;
        Close();
    }
}
