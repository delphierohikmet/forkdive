using Microsoft.UI.Dispatching;
using Microsoft.UI.Xaml;

namespace ForkdiveUI;

public partial class App : Application
{
    readonly CorePipe _pipe = new();
    DispatcherQueue _ui = null!;
    BarWindow? _bar;
    SettingsWindow? _settings;
    SettingsState? _lastSettings;

    public App() => InitializeComponent();

    protected override void OnLaunched(LaunchActivatedEventArgs args)
    {
        _ui = DispatcherQueue.GetForCurrentThread();
        Lang.Use(Lang.Saved());
        _bar = new BarWindow(_pipe, OpenSettings, Quit);
        _pipe.Received += ev => _ui.TryEnqueue(() => Handle(ev));
        _pipe.ConnectionChanged += up => _ui.TryEnqueue(() => _bar?.SetConnected(up));
        _pipe.Start();
        _bar.ShowBar();
        if (Program.WakeEvent != 0)
        {
            var wake = new Thread(() =>
            {
                while (Native.WaitForSingleObject(Program.WakeEvent, 0xFFFFFFFF) == 0)
                    _ui.TryEnqueue(() => _bar?.ShowBar());
            }) { IsBackground = true, Name = "forkdive-wake" };
            wake.Start();
        }
    }

    void Handle(CoreEvent ev)
    {
        if (_bar is null) return;
        switch (ev)
        {
            case CoreEvent.Ui u: _bar.Apply(u.State); break;
            case CoreEvent.Level l: _bar.SetLevel(l.Value); break;
            case CoreEvent.Show: _bar.ShowBar(); break;
            case CoreEvent.Hide: _bar.HideBar(notify: false); break;
            case CoreEvent.Toggle:
                if (_bar.IsShown) _bar.HideBar(notify: false); else _bar.ShowBar();
                break;
            case CoreEvent.Peek: _bar.Peek(); break;
            case CoreEvent.Quit: Quit(); break;
            case CoreEvent.Settings s:
                _lastSettings = s.State;
                if (s.State.Value.Lang != "" && Lang.Use(s.State.Value.Lang)) { _bar.Translate(); _settings?.Translate(); }
                _settings?.Apply(s.State);
                break;
        }
    }

    void OpenSettings()
    {
        if (_settings is null)
        {
            _settings = new SettingsWindow(_pipe);
            _settings.Closed += (_, _) => _settings = null;
        }
        if (_lastSettings is not null) _settings.Apply(_lastSettings);
        _settings.Activate();
    }

    void Quit()
    {
        _pipe.Send(Protocol.Simple("quit"));
        _pipe.Dispose();
        _settings?.Close();
        _bar?.CloseAll();
        Exit();
    }
}
