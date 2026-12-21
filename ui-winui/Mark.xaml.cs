using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Animation;
using Windows.UI.ViewManagement;

namespace ForkdiveUI;

/// <summary>The Forkdive mark. While <see cref="Assembling"/> its pieces keep sliding apart along the cuts and
/// locking together again. Only transforms and opacity move, so the compositor runs it, not the UI thread.</summary>
public sealed partial class Mark : UserControl
{
    const double Cycle = 1.7, Stagger = 0.07, Reach = 16;
    static readonly UISettings Preferences = new();

    Storyboard? _loop, _settle;
    bool _assembling, _watching;

    public Mark()
    {
        InitializeComponent();
        foreach (var piece in Pieces.Children) piece.RenderTransform = new TranslateTransform();
    }

    /// <summary>False when "Animation effects" is off in Windows.</summary>
    public static bool MotionAllowed => Preferences.AnimationsEnabled;

    public bool Assembling
    {
        get => _assembling;
        set
        {
            if (_assembling == value) return;
            _assembling = value;
            if (!_watching)
            {
                _watching = true;
                Preferences.AnimationsEnabledChanged += (_, _) => DispatcherQueue.TryEnqueue(Update);
            }
            Update();
        }
    }

    void Update()
    {
        bool run = _assembling && MotionAllowed;
        if (run == (_loop is not null)) return;
        _settle?.Stop();
        _settle = null;
        if (run)
        {
            _loop = Loop();
            _loop.Begin();
            return;
        }
        var loop = _loop!;
        _loop = null;
        if (!MotionAllowed) { loop.Stop(); return; }
        // Pieces glide home from wherever they are, then every clock stops.
        var settle = _settle = Settle();
        settle.Completed += (_, _) =>
        {
            loop.Stop();
            settle.Stop();
            if (_settle == settle) _settle = null;
        };
        loop.Pause();
        settle.Begin();
    }

    Storyboard Loop()
    {
        var board = new Storyboard { Duration = TimeSpan.FromSeconds(Cycle), RepeatBehavior = RepeatBehavior.Forever };
        for (int i = 0; i < Pieces.Children.Count; i++)
        {
            var piece = Pieces.Children[i];
            double side = i % 2 == 0 ? 1 : -1; // neighbours leave to opposite sides
            Add(board, piece.RenderTransform, "X", Keys(i, 0, side * Reach));
            Add(board, piece.RenderTransform, "Y", Keys(i, 0, side * Reach * -0.51)); // the slope of the cuts
            Add(board, piece, "Opacity", Keys(i, 1, 0));
        }
        return board;
    }

    static DoubleAnimationUsingKeyFrames Keys(int index, double home, double away)
    {
        double start = index * Stagger;
        var frames = new DoubleAnimationUsingKeyFrames();
        void Key(double at, double value, double x1, double y1, double x2, double y2) => frames.KeyFrames.Add(new SplineDoubleKeyFrame
        {
            KeyTime = KeyTime.FromTimeSpan(TimeSpan.FromSeconds(at)),
            Value = value,
            KeySpline = new KeySpline { ControlPoint1 = new(x1, y1), ControlPoint2 = new(x2, y2) },
        });
        Key(start, home, 0, 0, 1, 1);
        Key(start + 0.28, away, 0.5, 0, 0.75, 0);
        Key(start + 0.36, away, 0, 0, 1, 1);
        Key(start + 0.95, home, 0.16, 1, 0.3, 1);
        return frames;
    }

    Storyboard Settle()
    {
        var board = new Storyboard();
        foreach (var piece in Pieces.Children)
        {
            Add(board, piece.RenderTransform, "X", To(0));
            Add(board, piece.RenderTransform, "Y", To(0));
            Add(board, piece, "Opacity", To(1));
        }
        return board;

        static DoubleAnimation To(double value) => new()
        {
            To = value,
            Duration = TimeSpan.FromMilliseconds(220),
            EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut },
        };
    }

    static void Add(Storyboard board, DependencyObject target, string property, Timeline animation)
    {
        Storyboard.SetTarget(animation, target);
        Storyboard.SetTargetProperty(animation, property);
        board.Children.Add(animation);
    }
}
