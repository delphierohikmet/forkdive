using System.Text.Json;
using System.Text.Json.Nodes;

namespace ForkdiveUI;

/// <summary>Full UI snapshot pushed by the core (<c>{"t":"ui",...}</c>).</summary>
public sealed record UiState(
    string Placeholder = "",
    string Text = "",
    string Mode = "",
    bool Live = false,
    bool Busy = false,
    bool Note = false,
    bool Question = false);

public sealed record ModelOption(string Id, string Label);
public sealed record BrainOption(string Id, string Label, bool Available, string? Path, IReadOnlyList<ModelOption> Models);
public sealed record EffortOption(string Id, string Label);
public sealed record SettingsOptions(IReadOnlyList<BrainOption> Brains, IReadOnlyList<EffortOption> Efforts,
    IReadOnlyList<EffortOption> Cursors, string? Error);

public sealed record SettingsValue(
    string Brain = "",
    string CodexModel = "",
    string ClaudeModel = "",
    string Effort = "",
    string PttLabel = "",
    string Cursor = "",
    string Language = "auto",
    string Lang = "",   // the language "auto" stands for
    bool Capturing = false);

public sealed record SettingsState(SettingsValue Value, SettingsOptions? Options, IReadOnlyList<EffortOption>? Languages = null);

public abstract record CoreEvent
{
    public sealed record Ui(UiState State) : CoreEvent;
    public sealed record Level(double Value) : CoreEvent;
    public sealed record Show : CoreEvent;
    public sealed record Hide : CoreEvent;
    public sealed record Toggle : CoreEvent;
    /// <summary>Show the bar without taking focus (push-to-talk pressed).</summary>
    public sealed record Peek : CoreEvent;
    public sealed record Quit : CoreEvent;
    public sealed record Settings(SettingsState State) : CoreEvent;
}

/// <summary>JSON-line protocol between forkdive-ui.exe and forkdive.py --core (see desktop/PROTOCOL.md).</summary>
public static class Protocol
{
    static string Str(JsonObject o, string key, string fallback = "") =>
        o[key] is JsonValue v && v.TryGetValue(out string? s) ? s : fallback;

    static bool Bool(JsonObject o, string key, bool fallback) =>
        o[key] is JsonValue v && v.TryGetValue(out bool b) ? b : fallback;

    /// <summary>Parses one line from the core. Unknown or malformed lines return null.</summary>
    public static CoreEvent? Parse(string line)
    {
        if (string.IsNullOrWhiteSpace(line)) return null;
        JsonObject? o;
        try { o = JsonNode.Parse(line) as JsonObject; }
        catch (JsonException) { return null; }
        if (o is null) return null;
        switch (Str(o, "t"))
        {
            case "ui":
                var d = new UiState();
                var busyMode = Str(o, "mode", d.Mode);
                return new CoreEvent.Ui(new UiState(
                    Str(o, "placeholder", d.Placeholder), Str(o, "text", d.Text), busyMode, Bool(o, "live", d.Live),
                    Bool(o, "busy", busyMode != ""), Bool(o, "note", d.Note), Bool(o, "question", d.Question)));
            case "level":
                double v = o["v"] is JsonValue jv && jv.TryGetValue(out double dv) ? dv : 0;
                return new CoreEvent.Level(Math.Clamp(double.IsFinite(v) ? v : 0, 0, 1));
            case "show": return new CoreEvent.Show();
            case "hide": return new CoreEvent.Hide();
            case "toggle": return new CoreEvent.Toggle();
            case "peek": return new CoreEvent.Peek();
            case "quit": return new CoreEvent.Quit();
            case "settings":
                if (o["value"] is not JsonObject val) return null;
                var value = new SettingsValue(Str(val, "brain"), Str(val, "codex_model"), Str(val, "claude_model"),
                    Str(val, "effort"), Str(val, "ptt_label"), Str(val, "cursor"),
                    Str(val, "language", "auto"), Str(val, "lang"), Bool(val, "capturing", false));
                return new CoreEvent.Settings(new SettingsState(value, ParseOptions(o["options"] as JsonObject), Choices(o, "languages")));
            default: return null;
        }
    }

    static List<EffortOption> Choices(JsonObject o, string key) => (o[key] as JsonArray ?? new JsonArray()).OfType<JsonObject>()
        .Select(e => new EffortOption(Str(e, "id"), Str(e, "label"))).ToList();

    static SettingsOptions? ParseOptions(JsonObject? o)
    {
        if (o is null) return null;
        var brains = (o["brains"] as JsonArray ?? new JsonArray()).OfType<JsonObject>().Select(b => new BrainOption(
            Str(b, "id"), Str(b, "label"), Bool(b, "available", true),
            b["path"] is JsonValue p && p.TryGetValue(out string? ps) ? ps : null,
            (b["models"] as JsonArray ?? new JsonArray()).OfType<JsonObject>()
                .Select(m => new ModelOption(Str(m, "id"), Str(m, "label"))).ToList())).ToList();
        string? error = o["error"] is JsonValue ev && ev.TryGetValue(out string? es) ? es : null;
        return new SettingsOptions(brains, Choices(o, "efforts"), Choices(o, "cursors"), error);
    }

    static string Line(JsonObject o) => o.ToJsonString(new JsonSerializerOptions
    {
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    }) + "\n";

    public static string Send(string text) => Line(new JsonObject { ["c"] = "send", ["text"] = text });
    public static string Simple(string command) => Line(new JsonObject { ["c"] = command });

    /// <summary>Partial settings update: only the given key is sent and saved by the core.</summary>
    public static string Setting(string key, string value) =>
        Line(new JsonObject { ["c"] = "settings", ["value"] = new JsonObject { [key] = value } });
}
