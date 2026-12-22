using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;

namespace ForkdiveUI;

/// <summary>Model, brain, speed and push-to-talk settings. Every change is sent to the core at once;
/// the core saves it and answers with a fresh settings snapshot.</summary>
public sealed partial class SettingsWindow : Window
{
    readonly CorePipe _pipe;
    bool _applying;
    SettingsState? _state;

    public SettingsWindow(CorePipe pipe)
    {
        _pipe = pipe;
        InitializeComponent();
        Translate();
        SystemBackdrop = new MicaBackdrop();
        AppWindow.SetIcon(Path.Combine(AppContext.BaseDirectory, "Assets", "Forkdive.ico"));
        if (AppWindow.Presenter is OverlappedPresenter p) { p.IsMaximizable = false; p.IsMinimizable = false; }
        double s = Native.GetDpiForWindow(WinRT.Interop.WindowNative.GetWindowHandle(this)) / 96.0;
        AppWindow.Resize(new Windows.Graphics.SizeInt32((int)(460 * s), (int)(640 * s)));
        var wa = Native.WorkArea();
        AppWindow.Move(new Windows.Graphics.PointInt32(
            wa.Left + (wa.Right - wa.Left - AppWindow.Size.Width) / 2,
            wa.Top + (wa.Bottom - wa.Top - AppWindow.Size.Height) / 2));
    }

    /// <summary>Puts every text in the current language; lists come translated from the core.</summary>
    public void Translate()
    {
        Title = Lang.T("settings.window");
        Heading.Text = Lang.T("settings.title");
        Scanning.Text = Lang.T("settings.scanning");
        LanguageTitle.Text = Lang.T("settings.language");
        BrainTitle.Text = Lang.T("settings.brain");
        BrainHelp.Text = Lang.T("settings.brain_help");
        CodexTitle.Text = Lang.T("settings.codex_model");
        ClaudeTitle.Text = Lang.T("settings.claude_model");
        EffortTitle.Text = Lang.T("settings.effort");
        CursorTitle.Text = Lang.T("settings.cursor");
        PttTitle.Text = Lang.T("settings.ptt");
        PttHelp.Text = Lang.T("settings.ptt_help");
        PttChange.Content = Lang.T("settings.ptt_change");
        Rescan.Content = Lang.T("settings.rescan");
        Done.Content = Lang.T("settings.close");
    }

    public void Apply(SettingsState state)
    {
        _state = state;
        _applying = true;
        try
        {
            var v = state.Value;
            PttLabel.Text = string.IsNullOrEmpty(v.PttLabel) ? "F8" : v.PttLabel;
            PttChange.IsEnabled = !v.Capturing;

            Languages.Items.Clear();
            foreach (var l in state.Languages ?? []) Languages.Items.Add(new ComboBoxItem { Content = l.Label, Tag = l.Id });
            Languages.SelectedIndex = (state.Languages ?? []).ToList().FindIndex(l => l.Id == v.Language);
            LanguageSection.Visibility = Languages.Items.Count > 0 ? Visibility.Visible : Visibility.Collapsed;

            var o = state.Options;
            Scanning.Visibility = o is null ? Visibility.Visible : Visibility.Collapsed;
            ErrorText.Text = o?.Error ?? "";
            ErrorText.Visibility = string.IsNullOrEmpty(o?.Error) ? Visibility.Collapsed : Visibility.Visible;
            var show = o is null ? Visibility.Collapsed : Visibility.Visible;
            BrainSection.Visibility = EffortSection.Visibility = CursorSection.Visibility = show;
            if (o is null) return;

            Brains.Items.Clear();
            foreach (var b in o.Brains)
            {
                Brains.Items.Add(new RadioButton
                {
                    Content = b.Available ? b.Label : b.Label + " · " + Lang.T("settings.missing"),
                    Tag = b.Id,
                    IsEnabled = b.Available,
                    IsChecked = b.Id == v.Brain, // SelectedIndex alone is lost before the items are drawn
                });
            }
            Brains.SelectedIndex = o.Brains.ToList().FindIndex(b => b.Id == v.Brain);

            FillModels(CodexModels, CodexSection, o.Brains.FirstOrDefault(b => b.Id == "codex"), v.CodexModel);
            FillModels(ClaudeModels, ClaudeSection, o.Brains.FirstOrDefault(b => b.Id == "claude"), v.ClaudeModel);

            FillChoices(Efforts, o.Efforts, v.Effort);
            FillChoices(Cursors, o.Cursors, v.Cursor);
        }
        finally { _applying = false; }
    }

    static void FillChoices(SelectorBar bar, IReadOnlyList<EffortOption> choices, string current)
    {
        bar.Items.Clear();
        foreach (var c in choices)
        {
            var item = new SelectorBarItem { Text = c.Label, Tag = c.Id };
            bar.Items.Add(item);
            if (c.Id == current) bar.SelectedItem = item;
        }
    }

    static void FillModels(ComboBox box, FrameworkElement section, BrainOption? brain, string current)
    {
        box.Items.Clear();
        if (brain is null || !brain.Available || brain.Models.Count == 0)
        {
            section.Visibility = Visibility.Collapsed;
            return;
        }
        section.Visibility = Visibility.Visible;
        foreach (var m in brain.Models) box.Items.Add(new ComboBoxItem { Content = m.Label, Tag = m.Id });
        box.SelectedIndex = brain.Models.ToList().FindIndex(m => m.Id == current);
    }

    void OnBrainChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_applying || Brains.SelectedItem is not RadioButton { Tag: string id } || id == _state?.Value.Brain) return;
        _pipe.Send(Protocol.Setting("brain", id));
    }

    void OnLanguageChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_applying || Languages.SelectedItem is not ComboBoxItem { Tag: string id }) return;
        _pipe.Send(Protocol.Setting("language", id));
    }

    void OnCodexChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_applying || CodexModels.SelectedItem is not ComboBoxItem { Tag: string id }) return;
        _pipe.Send(Protocol.Setting("codex_model", id));
    }

    void OnClaudeChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_applying || ClaudeModels.SelectedItem is not ComboBoxItem { Tag: string id }) return;
        _pipe.Send(Protocol.Setting("claude_model", id));
    }

    void OnEffortChanged(SelectorBar sender, SelectorBarSelectionChangedEventArgs e)
    {
        if (_applying || sender.SelectedItem is not { Tag: string id }) return;
        _pipe.Send(Protocol.Setting("effort", id));
    }

    void OnCursorChanged(SelectorBar sender, SelectorBarSelectionChangedEventArgs e)
    {
        if (_applying || sender.SelectedItem is not { Tag: string id }) return;
        _pipe.Send(Protocol.Setting("cursor", id));
    }

    void OnPttChange(object sender, RoutedEventArgs e)
    {
        PttLabel.Text = Lang.T("settings.ptt_press");
        PttChange.IsEnabled = false;
        _pipe.Send(Protocol.Simple("ptt_capture"));
    }

    void OnRefresh(object sender, RoutedEventArgs e)
    {
        Scanning.Visibility = Visibility.Visible;
        _pipe.Send(Protocol.Simple("refresh"));
    }

    void OnClose(object sender, RoutedEventArgs e) => Close();
}
