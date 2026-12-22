using System.Globalization;
using System.Text.Json;

namespace ForkdiveUI;

/// <summary>The interface's words, from the same files the core uses (desktop/lang). See desktop/i18n.py.</summary>
public static class Lang
{
    const string Fallback = "en";
    static readonly string Folder = Path.Combine(AppContext.BaseDirectory, "Assets", "lang");
    static readonly Dictionary<string, string> English = Read(Fallback);
    static Dictionary<string, string> _words = English;

    public static string Code { get; private set; } = "";

    static Dictionary<string, string> Read(string code) =>
        JsonSerializer.Deserialize<Dictionary<string, string>>(File.ReadAllText(Path.Combine(Folder, code + ".json")))!;

    static bool Has(string code) => code != "" && code.All(char.IsLetter) && File.Exists(Path.Combine(Folder, code + ".json"));

    /// <summary>"auto" or a code. True if the language changed. A language without a file becomes the system's, then English.</summary>
    public static bool Use(string choice)
    {
        if (!Has(choice)) choice = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;
        if (!Has(choice)) choice = Fallback;
        if (choice == Code) return false;
        _words = Read(choice);
        Code = choice;
        return true;
    }

    public static string T(string key) => _words.GetValueOrDefault(key) ?? English.GetValueOrDefault(key) ?? key;

    /// <summary>The saved choice, for the words shown before the core answers.</summary>
    public static string Saved()
    {
        if (Environment.GetEnvironmentVariable("FORKDIVE_LANG") is { Length: > 0 } forced) return forced;
        try
        {
            var file = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Forkdive", "settings.json");
            using var doc = JsonDocument.Parse(File.ReadAllText(file));
            return doc.RootElement.TryGetProperty("language", out var v) && v.ValueKind == JsonValueKind.String ? v.GetString()! : "auto";
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException) { return "auto"; }
    }
}
