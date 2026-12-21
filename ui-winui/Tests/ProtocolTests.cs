using ForkdiveUI;
using Xunit;

public class ProtocolTests
{
    [Fact]
    public void ParsesFullUiSnapshot()
    {
        var ev = Protocol.Parse("{\"t\":\"ui\",\"placeholder\":\"Dinliyorum…\",\"text\":\"bir\\nikinci satır\",\"mode\":\"agent\",\"live\":true,\"busy\":true,\"note\":true,\"question\":true}");
        Assert.Equal(new UiState("Dinliyorum…", "bir\nikinci satır", "agent", true, true, true, true), Assert.IsType<CoreEvent.Ui>(ev).State);
    }

    [Fact]
    public void PartialUiUsesDefaultsAndDerivesBusy()
    {
        var ui = Assert.IsType<CoreEvent.Ui>(Protocol.Parse("{\"t\":\"ui\",\"mode\":\"voice\"}")).State;
        Assert.Equal("", ui.Placeholder);
        Assert.True(ui.Busy);
        Assert.False(ui.Note);
    }

    [Theory]
    [InlineData("{\"t\":\"level\",\"v\":0.42}", 0.42)]
    [InlineData("{\"t\":\"level\",\"v\":3}", 1.0)]
    [InlineData("{\"t\":\"level\",\"v\":-1}", 0.0)]
    [InlineData("{\"t\":\"level\"}", 0.0)]
    public void LevelIsClamped(string line, double expected) =>
        Assert.Equal(expected, Assert.IsType<CoreEvent.Level>(Protocol.Parse(line)).Value, 3);

    [Theory]
    [InlineData("{\"t\":\"show\"}", typeof(CoreEvent.Show))]
    [InlineData("{\"t\":\"hide\"}", typeof(CoreEvent.Hide))]
    [InlineData("{\"t\":\"toggle\"}", typeof(CoreEvent.Toggle))]
    [InlineData("{\"t\":\"peek\"}", typeof(CoreEvent.Peek))]
    [InlineData("{\"t\":\"quit\"}", typeof(CoreEvent.Quit))]
    public void ParsesVisibility(string line, Type type) => Assert.IsType(type, Protocol.Parse(line));

    [Theory]
    [InlineData("")]
    [InlineData("   ")]
    [InlineData("not json")]
    [InlineData("[1,2]")]
    [InlineData("{\"t\":\"unknown\"}")]
    [InlineData("{\"t\":\"settings\"}")]
    public void IgnoresMalformedOrUnknown(string line) => Assert.Null(Protocol.Parse(line));

    [Fact]
    public void ParsesSettingsWithOptionsAndPttLabel()
    {
        var line = "{\"t\":\"settings\",\"value\":{\"brain\":\"claude\",\"codex_model\":\"gpt-6.1-terra\",\"claude_model\":\"claude-haiku-5-5\",\"effort\":\"low\",\"ptt_vk\":5,\"cursor\":\"fast\",\"ptt_label\":\"Fare yan tuşu (geri)\"},"
                 + "\"options\":{\"brains\":[{\"id\":\"codex\",\"label\":\"ChatGPT · Codex CLI\",\"available\":false,\"models\":[{\"id\":\"gpt-6.1-terra\",\"label\":\"GPT-6.1 Terra\"}]}],"
                 + "\"efforts\":[{\"id\":\"low\",\"label\":\"Hızlı\"}],\"cursors\":[{\"id\":\"fast\",\"label\":\"Anında\"}]}}";
        var s = Assert.IsType<CoreEvent.Settings>(Protocol.Parse(line)).State;
        Assert.Equal(new SettingsValue("claude", "gpt-6.1-terra", "claude-haiku-5-5", "low", "Fare yan tuşu (geri)", "fast"), s.Value);
        var codex = Assert.Single(s.Options!.Brains);
        Assert.False(codex.Available);
        Assert.Equal("GPT-6.1 Terra", Assert.Single(codex.Models).Label);
        Assert.Equal("Hızlı", Assert.Single(s.Options.Efforts).Label);
        Assert.Equal("fast", Assert.Single(s.Options.Cursors).Id);
    }

    [Fact]
    public void SettingsWithoutOptions() =>
        Assert.Null(Assert.IsType<CoreEvent.Settings>(Protocol.Parse("{\"t\":\"settings\",\"value\":{\"brain\":\"auto\"}}")).State.Options);

    [Fact]
    public void SerializesCommandsExactly()
    {
        Assert.Equal("{\"c\":\"send\",\"text\":\"Paint'i aç\"}\n", Protocol.Send("Paint'i aç"));
        Assert.Equal("{\"c\":\"abort\"}\n", Protocol.Simple("abort"));
        Assert.Equal("{\"c\":\"ptt_capture\"}\n", Protocol.Simple("ptt_capture"));
        Assert.Equal("{\"c\":\"settings\",\"value\":{\"effort\":\"high\"}}\n", Protocol.Setting("effort", "high"));
    }

    [Fact]
    public void TurkishTextRoundTrips()
    {
        const string text = "Şu ğüıöç İĞÜŞÖÇ \"tırnak\" ve\nyeni satır";
        var line = Protocol.Send(text);
        Assert.DoesNotContain("\\u", line);
        Assert.EndsWith("\n", line);
        var back = System.Text.Json.Nodes.JsonNode.Parse(line)!["text"]!.GetValue<string>();
        Assert.Equal(text, back);
    }
}
