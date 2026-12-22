using System.Runtime.InteropServices;
using Microsoft.UI.Input;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media;
using Windows.Graphics;
using Windows.System;

namespace ForkdiveUI;

/// <summary>The bar: a small acrylic composer at the bottom centre of the screen.</summary>
public sealed partial class BarWindow : Window
{
    const double BarWidth = 420, BarHeight = 36, MaxInputHeight = 124;

    readonly CorePipe _pipe;
    readonly Action _openSettings, _quit;
    readonly nint _hwnd;
    readonly BubbleWindow _bubble;
    readonly DispatcherTimer _anim = new() { Interval = TimeSpan.FromMilliseconds(16) };
    readonly ScaleTransform[] _bars;
    readonly TextBlock _ruler = new() { FontSize = 13, TextWrapping = TextWrapping.Wrap };
    readonly double[] _barTarget = new double[4];
    UiState _state = new();
    bool _connected, _userMoved, _exiting, _active, _peeking;
    nint _previous;      // the window the user came from; it gets the keyboard back after sending
    int _peekTicket;
    double _level, _phase;
    PointInt32? _dragOffset;

    public bool IsShown { get; private set; }

    public BarWindow(CorePipe pipe, Action openSettings, Action quit)
    {
        _pipe = pipe; _openSettings = openSettings; _quit = quit;
        InitializeComponent();
        _hwnd = WinRT.Interop.WindowNative.GetWindowHandle(this);
        _bars = new[] { Bar0, Bar1, Bar2, Bar3 };

        SystemBackdrop = new ClearBackdrop();
        Glass.SystemBackdrop = new LiveAcrylic();
        var presenter = OverlappedPresenter.Create();
        presenter.SetBorderAndTitleBar(false, false);
        presenter.IsResizable = false;
        presenter.IsMaximizable = false;
        presenter.IsMinimizable = false;
        presenter.IsAlwaysOnTop = true;
        AppWindow.SetPresenter(presenter);
        AppWindow.IsShownInSwitchers = false;
        AppWindow.SetIcon(Path.Combine(AppContext.BaseDirectory, "Assets", "Forkdive.ico"));
        Native.StyleOverlay(_hwnd);

        Root.PointerEntered += (_, _) => HoverWash.Opacity = 1;
        Root.PointerExited += (_, _) => HoverWash.Opacity = 0;
        Activated += (_, e) =>
        {
            _active = e.WindowActivationState != WindowActivationState.Deactivated;
            if (_active) _peeking = false;
            FocusRing.Opacity = _active ? 1 : 0;
            Render();
            if (_active) FocusInput();
        };
        Input.Loaded += (_, _) => { if (_active) FocusInput(); };
        AppWindow.Closing += (_, e) => { if (_exiting) return; e.Cancel = true; HideBar(notify: true); };
        _anim.Tick += (_, _) => Animate();
        _bubble = new BubbleWindow();
        Translate();
        Place();
    }

    /// <summary>The field cannot take focus until it is in the visual tree, so this runs after layout.</summary>
    void FocusInput() => DispatcherQueue.TryEnqueue(Microsoft.UI.Dispatching.DispatcherQueuePriority.Low,
        () => Input.Focus(FocusState.Programmatic));

    double Scale => Native.GetDpiForWindow(_hwnd) / 96.0;

    /// <summary>Bottom centre of the primary work area, just above the taskbar (unless the user dragged it).</summary>
    void Place()
    {
        double s = Scale;
        int w = (int)Math.Round(BarWidth * s);
        int h = (int)Math.Round(DesiredHeight() * s);
        if (_userMoved)
        {
            var p = AppWindow.Position;
            int bottom = p.Y + AppWindow.Size.Height;
            AppWindow.MoveAndResize(new RectInt32(p.X, bottom - h, w, h));
        }
        else
        {
            var wa = Native.WorkArea();
            AppWindow.MoveAndResize(new RectInt32(wa.Left + (wa.Right - wa.Left - w) / 2, wa.Bottom - h - (int)(24 * s), w, h));
        }
        PlaceBubble();
    }

    double DesiredHeight()
    {
        if (string.IsNullOrEmpty(Input.Text)) return BarHeight;
        // The text box reports its previous height until the next layout pass, so a separate ruler does the measuring.
        _ruler.Text = Input.Text.EndsWith('\r') ? Input.Text + " " : Input.Text;
        _ruler.Measure(new Windows.Foundation.Size(Math.Max(100, Input.ActualWidth - 6), double.PositiveInfinity));
        return Math.Clamp(_ruler.DesiredSize.Height + 18, BarHeight, MaxInputHeight);
    }

    void PlaceBubble()
    {
        var p = AppWindow.Position;
        _bubble.PlaceAbove(new RectInt32(p.X, p.Y, AppWindow.Size.Width, AppWindow.Size.Height), Scale);
    }

    public void ShowBar()
    {
        if (Native.OtherForeground() is var other and not 0) _previous = other;
        _peeking = false;
        Place();
        AppWindow.Show(true);
        Activate();
        Native.SetForegroundWindow(_hwnd);
        Native.KeepOnTop(_hwnd);
        IsShown = true;
        Render();
        FocusInput();
        if (!string.IsNullOrWhiteSpace(_state.Text)) _bubble.ShowText(_state.Text);
    }

    /// <summary>Shows the bar without taking the keyboard; it leaves by itself once the work is over.</summary>
    public void Peek()
    {
        if (IsShown) return;
        Place();
        AppWindow.Show(false);
        Native.KeepOnTop(_hwnd);
        IsShown = _peeking = true;
        Render();
    }

    async void LeaveAfterPeek()
    {
        int ticket = ++_peekTicket;
        await Task.Delay(4000);
        if (ticket == _peekTicket && _peeking && !Occupied) HideBar(notify: false);
    }

    bool Occupied => _state.Busy || _state.Live || _state.Note || _state.Question || _state.Text.Length > 0;

    /// <summary>Hides the bar. <paramref name="notify"/> tells the core the user dismissed it.</summary>
    public void HideBar(bool notify)
    {
        if (!IsShown) return;
        IsShown = _peeking = false;
        Render();
        AppWindow.Hide();
        GiveBack();
        _bubble.HideText();
        if (notify && (_state.Busy || _state.Live)) _pipe.Send(Protocol.Simple("abort"));
    }

    /// <summary>Returns the keyboard to the window the user came from, so Forkdive's typing lands there.</summary>
    void GiveBack()
    {
        if (_active && _previous != 0) Native.SetForegroundWindow(_previous);
    }

    public void CloseAll()
    {
        _anim.Stop();
        _bubble.CloseForGood();
        _exiting = true;
        Close();
    }

    public void SetConnected(bool up)
    {
        _connected = up;
        Render();
    }

    public void Apply(UiState state)
    {
        bool textChanged = state.Text != _state.Text;
        _state = state;
        Render();
        if (textChanged && IsShown)
        {
            if (string.IsNullOrWhiteSpace(state.Text)) _bubble.HideText();
            else { _bubble.ShowText(state.Text); PlaceBubble(); }
        }
        if (_peeking) { if (Occupied) _peekTicket++; else LeaveAfterPeek(); }
    }

    public void SetLevel(double v) => _level = v;

    /// <summary>Puts every text in the current language.</summary>
    public void Translate()
    {
        MenuSettings.Text = Lang.T("bar.settings");
        MenuClear.Text = Lang.T("bar.new");
        MenuQuit.Text = Lang.T("bar.quit");
        ToolTipService.SetToolTip(LogoHost, Lang.T("bar.drag"));
        AutomationProperties.SetName(Input, Lang.T("bar.input"));
        StopHintText.Text = Lang.T("bar.stop_hint");
        AutomationProperties.SetName(Mic, Lang.T("bar.listen"));
        AutomationProperties.SetName(Stop, Lang.T("bar.stop"));
        ToolTipService.SetToolTip(Stop, Lang.T("bar.stop") + " · Esc");
        Render();
    }

    void Render()
    {
        bool busy = _state.Busy, listening = _state.Live;
        Hint.Text = _connected ? _state.Placeholder : Lang.T("bar.starting");
        bool empty = string.IsNullOrEmpty(Input.Text);
        bool stopHint = busy && !_state.Note;
        Hint.Visibility = empty && !stopHint ? Visibility.Visible : Visibility.Collapsed;
        StopHint.Visibility = empty && stopHint ? Visibility.Visible : Visibility.Collapsed;
        StopKey.Text = _active ? "Esc" : "Esc Esc";
        Stop.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
        MicGlyph.Visibility = listening ? Visibility.Collapsed : Visibility.Visible;
        Waveform.Visibility = listening ? Visibility.Visible : Visibility.Collapsed;
        MicHelp.Text = Lang.T(listening ? "bar.unlisten" : "bar.listen");
        // Pieces assemble while the core starts or a request runs; they rest while the core waits for the user.
        Logo.Assembling = IsShown && (!_connected || busy && (listening || !_state.Note));
        if (listening && IsShown) { if (!_anim.IsEnabled) _anim.Start(); }
        else { _anim.Stop(); ResetAnimation(); }
    }

    void ResetAnimation()
    {
        LogoScale.ScaleX = LogoScale.ScaleY = 1;
        foreach (var b in _bars) b.ScaleY = 0.2;
        _level = 0;
    }

    /// <summary>~60 fps while listening: the waveform follows the microphone level and the logo breathes with it.</summary>
    void Animate()
    {
        _phase += 0.016;
        for (int i = 0; i < 4; i++)
        {
            double wobble = 0.55 + 0.45 * Math.Sin(_phase * (7 + i * 1.7) + i * 1.3);
            _barTarget[i] = Math.Clamp(0.2 + _level * 0.95 * wobble, 0.2, 1);
            _bars[i].ScaleY += (_barTarget[i] - _bars[i].ScaleY) * 0.35;
        }
        LogoScale.ScaleX = LogoScale.ScaleY = Logo.Assembling || !Mark.MotionAllowed
            ? 1 : 1 + 0.06 * Math.Sin(_phase * 5) + _level * 0.08;
    }

    void Submit()
    {
        var text = Input.Text.Trim();
        if (text.Length == 0) return;
        _pipe.Send(Protocol.Send(text));
        Input.Text = "";
        GiveBack();
        Glow.Opacity = 1;
        DispatcherQueue.TryEnqueue(Microsoft.UI.Dispatching.DispatcherQueuePriority.Low, async () =>
        {
            await Task.Delay(260);
            Glow.Opacity = 0;
        });
    }

    /// <summary>Preview, because a multi-line text box keeps Enter for itself.</summary>
    void OnInputKeyDown(object sender, KeyRoutedEventArgs e)
    {
        var shift = InputKeyboardSource.GetKeyStateForCurrentThread(VirtualKey.Shift)
            .HasFlag(Windows.UI.Core.CoreVirtualKeyStates.Down);
        var ctrl = InputKeyboardSource.GetKeyStateForCurrentThread(VirtualKey.Control)
            .HasFlag(Windows.UI.Core.CoreVirtualKeyStates.Down);
        switch (e.Key)
        {
            case VirtualKey.Enter when !shift:
                e.Handled = true;
                Submit();
                break;
            case VirtualKey.Escape:
                e.Handled = true;
                if (Input.Text.Length > 0) Input.Text = "";
                else if (_state.Busy || _state.Live) _pipe.Send(Protocol.Simple("abort"));
                else HideBar(notify: true);
                break;
            case (VirtualKey)188 when ctrl: // Ctrl+,
                e.Handled = true;
                _openSettings();
                break;
        }
    }

    void OnInputChanged(object sender, TextChangedEventArgs e)
    {
        Render();
        Place();
    }

    void OnMic(object sender, RoutedEventArgs e) => _pipe.Send(Protocol.Simple("voice"));
    void OnStop(object sender, RoutedEventArgs e) => _pipe.Send(Protocol.Simple("abort"));
    void OnMenuSettings(object sender, RoutedEventArgs e) => _openSettings();
    void OnMenuClear(object sender, RoutedEventArgs e) => _pipe.Send(Protocol.Simple("clear"));
    void OnMenuQuit(object sender, RoutedEventArgs e) => _quit();

    [DllImport("user32.dll")] static extern bool GetCursorPos(out PointInt32 p);

    void OnDragStart(object sender, PointerRoutedEventArgs e)
    {
        if (!e.GetCurrentPoint(LogoHost).Properties.IsLeftButtonPressed) return;
        GetCursorPos(out var c);
        var p = AppWindow.Position;
        _dragOffset = new PointInt32(c.X - p.X, c.Y - p.Y);
        LogoHost.CapturePointer(e.Pointer);
    }

    void OnDragMove(object sender, PointerRoutedEventArgs e)
    {
        if (_dragOffset is not { } off) return;
        GetCursorPos(out var c);
        AppWindow.Move(new PointInt32(c.X - off.X, c.Y - off.Y));
        _userMoved = true;
        PlaceBubble();
    }

    void OnDragEnd(object sender, PointerRoutedEventArgs e)
    {
        _dragOffset = null;
        LogoHost.ReleasePointerCapture(e.Pointer);
    }
}
