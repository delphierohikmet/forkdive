# Sahte çekirdek: arayüzü gerçek Forkdive'a dokunmadan denemek için. Kullanım: FakeCore.ps1 -Pipe ForkdiveTest -Log out.txt
param([string]$Pipe = "ForkdiveTest", [string]$Log = "fakecore.log", [int]$Seconds = 30,
    [int]$BusyAt = -1, [int]$BusyFor = 5, [string]$Lang = "tr")  # BusyAt: bağlandıktan kaç saniye sonra kendiliğinden "çalışıyor" olsun
$utf8 = New-Object System.Text.UTF8Encoding($false)
$srv = New-Object System.IO.Pipes.NamedPipeServerStream($Pipe, [System.IO.Pipes.PipeDirection]::InOut, 1,
    [System.IO.Pipes.PipeTransmissionMode]::Byte, [System.IO.Pipes.PipeOptions]::Asynchronous)
$srv.WaitForConnection()
$w = New-Object System.IO.StreamWriter($srv, $utf8); $w.AutoFlush = $true
$r = New-Object System.IO.StreamReader($srv, $utf8)
function Out($o) { $w.WriteLine(($o | ConvertTo-Json -Compress -Depth 8)) }
$opts = @{ brains = @(
    @{ id = "auto"; label = "Otomatik · önce ChatGPT, kota dolunca Claude"; available = $true; models = @() },
    @{ id = "codex"; label = "ChatGPT · Codex CLI"; available = $true; models = @(@{ id = "gpt-6.1-terra"; label = "GPT-6.1 Terra" }) },
    @{ id = "claude"; label = "Claude · Claude Code CLI"; available = $true; models = @(@{ id = "claude-haiku-5-5"; label = "Claude Haiku 5.5 · en hızlı" }, @{ id = "claude-sonnet-5-5"; label = "Claude Sonnet 5.5 · hızlı" }) });
  efforts = @(@{ id = "low"; label = "Hızlı" }, @{ id = "medium"; label = "Dengeli" }, @{ id = "high"; label = "Derin" });
  cursors = @(@{ id = "fast"; label = "Anında" }, @{ id = "balanced"; label = "Dengeli" }, @{ id = "deliberate"; label = "Yavaş" }) }
$value = @{ brain = "claude"; codex_model = "gpt-6.1-terra"; claude_model = "claude-haiku-5-5"; effort = "low"; cursor = "balanced"; ptt_label = "F8"; language = $Lang; lang = $Lang }
$langs = @(@{ id = "auto"; label = "Same as the system" }, @{ id = "en"; label = "English" }, @{ id = "tr"; label = "Türkçe" })
Out @{ t = "ui"; placeholder = "Yaz ya da F8 basılı tut, söyle"; text = "" }
Out @{ t = "settings"; value = $value; options = $opts; languages = $langs }
$pending = $r.ReadLineAsync()
$start = Get-Date; $end = $start.AddSeconds($Seconds); $busy = $false
while ((Get-Date) -lt $end -and $srv.IsConnected) {
    $t = ((Get-Date) - $start).TotalSeconds
    $due = $BusyAt -ge 0 -and $t -ge $BusyAt -and $t -lt $BusyAt + $BusyFor
    if ($due -ne $busy) {
        $busy = $due
        if ($busy) { Out @{ t = "ui"; mode = "agent"; busy = $true } } else { Out @{ t = "ui"; placeholder = "Yaz ya da F8 basılı tut, söyle" } }
    }
    if ($pending.Wait(100)) {
        $line = $pending.Result; if ($null -eq $line) { break }
        Add-Content -Path $Log -Value $line -Encoding utf8
        $m = $line | ConvertFrom-Json
        switch ($m.c) {
            "send" { Out @{ t = "ui"; mode = "agent"; busy = $true } }
            "abort" { Out @{ t = "ui"; placeholder = "Yaz ya da F8 basılı tut, söyle" } }
            "voice" { Out @{ t = "ui"; placeholder = "Dinliyorum…"; live = $true; note = $true }
                      1..15 | % { Out @{ t = "level"; v = [math]::Round((Get-Random -Maximum 100) / 100, 2) }; Start-Sleep -Milliseconds 50 } }
            "ptt_capture" { $value.ptt_label = "Fare yan tuşu (geri)"; Out @{ t = "settings"; value = $value; options = $opts; languages = $langs } }
            "settings" { foreach ($p in $m.value.PSObject.Properties) { $value[$p.Name] = $p.Value; if ($p.Name -eq "language") { $value.lang = $p.Value } }; Out @{ t = "settings"; value = $value; options = $opts; languages = $langs } }
            "quit" { break }
        }
        $pending = $r.ReadLineAsync()
    }
}
$srv.Dispose()
