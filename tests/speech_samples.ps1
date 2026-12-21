Add-Type -AssemblyName System.Speech
$folder=Join-Path $env:TEMP ForkdiveTTS
New-Item -ItemType Directory -Force $folder | Out-Null
$tts=New-Object System.Speech.Synthesis.SpeechSynthesizer
$tts.SelectVoice('Microsoft Tolga')
$fmt=[System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,16,1)
$i=0
try {
 foreach($phrase in @('Not defterini aç','Hesap makinesini aç','Kromu aç','Klod uygulamasını aç','Not defterini açma','Hesap makinesini açma','Kromu açma','Dur','İptal','Mesaj kutusuna selam yaz')){
  foreach($rate in @(-1,1,3)){
   $tts.Rate=$rate
   $tts.SetOutputToWaveFile("$folder\$i.wav",$fmt)
   $tts.Speak($phrase)
   $tts.SetOutputToNull()
   $i++
  }
 }
} finally {$tts.Dispose()}
