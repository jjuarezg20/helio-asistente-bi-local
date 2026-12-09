# Windows PowerShell 5.1 / local System.Speech only. Input is JSON via stdin,
# never executable command text; no audio is recorded or written to a file.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::InputEncoding = New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding
$synth = $null
$sapi = $null
try {
    $request = [Console]::In.ReadToEnd() | ConvertFrom-Json
    $engine = 'System.Speech'
    $voices = @()
    try {
        Add-Type -AssemblyName System.Speech
        $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
        $voices = @($synth.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object {
            [pscustomobject]@{ Name = $_.VoiceInfo.Name; Culture = $_.VoiceInfo.Culture.Name;
                Gender = $_.VoiceInfo.Gender.ToString(); Token = $null }
        })
        if ($voices.Count -eq 0) { throw 'No se encontraron voces System.Speech.' }
    }
    catch {
        if ($null -ne $synth) { $synth.Dispose(); $synth = $null }
        $engine = 'SAPI'
        $sapi = New-Object -ComObject SAPI.SpVoice
        $tokens = $sapi.GetVoices('', '')
        $voices = @(for ($index = 0; $index -lt $tokens.Count; $index++) {
            $token = $tokens.Item($index)
            $culture = ''
            $gender = ''
            try {
                $lcid = [Convert]::ToInt32(($token.GetAttribute('Language') -split ';')[0], 16)
                $culture = [Globalization.CultureInfo]::GetCultureInfo($lcid).Name
            } catch { }
            try { $gender = $token.GetAttribute('Gender') } catch { }
            [pscustomobject]@{ Name = $token.GetDescription(); Culture = $culture;
                Gender = $gender; Token = $token }
        })
    }

    if ($request.action -eq 'voices') {
        $items = @($voices | ForEach-Object {
            @{ name = $_.Name; culture = $_.Culture; gender = $_.Gender; engine = $engine }
        })
        [Console]::Out.WriteLine((ConvertTo-Json -InputObject $items -Compress))
    }
    elseif ($request.action -eq 'speak') {
        if ($voices.Count -eq 0) { throw 'Windows no tiene voces locales habilitadas.' }
        $language = [string]$request.language
        if ([string]::IsNullOrWhiteSpace($language)) { $language = 'es' }
        $selected = $null
        $warning = $null
        if (-not [string]::IsNullOrWhiteSpace([string]$request.voice)) {
            $selected = $voices | Where-Object {
                $_.Name -eq [string]$request.voice
            } | Select-Object -First 1
            if ($null -eq $selected) {
                $warning = 'La voz configurada no esta instalada; se usara una voz disponible.'
            }
        }
        if ($null -eq $selected) {
            $selected = $voices | Where-Object {
                $_.Culture -eq $language
            } | Select-Object -First 1
        }
        if ($null -eq $selected) {
            $prefix = ($language -split '-')[0]
            $selected = $voices | Where-Object {
                ($_.Culture -split '-')[0] -eq $prefix
            } | Select-Object -First 1
        }
        if ($null -eq $selected) {
            $warning = "No hay voz local para '$language'; se usa la voz predeterminada de Windows."
        }
        $rate = [Math]::Max(-10, [Math]::Min(10, [int]$request.rate))
        $volume = [Math]::Max(0, [Math]::Min(100, [int]$request.volume))
        if ($null -ne $synth) {
            if ($null -ne $selected) { $synth.SelectVoice($selected.Name) }
            $synth.Rate = $rate
            $synth.Volume = $volume
            $synth.SetOutputToDefaultAudioDevice()
            $synth.Speak([string]$request.text)
            $voiceName = $synth.Voice.Name
        }
        else {
            if ($null -ne $selected) { $sapi.Voice = $selected.Token }
            $sapi.Rate = $rate
            $sapi.Volume = $volume
            # SVSFIsNotXML: treat generated text literally, never as speech XML.
            [void]$sapi.Speak([string]$request.text, 16)
            $voiceName = $sapi.Voice.GetDescription()
        }
        [Console]::Out.WriteLine((@{ voice = $voiceName; engine = $engine; warning = $warning } | ConvertTo-Json -Compress))
    }
    else { throw 'Operacion de voz no reconocida.' }
}
catch {
    [Console]::Error.WriteLine((@{ error = $_.Exception.Message } | ConvertTo-Json -Compress))
    exit 1
}
finally {
    if ($null -ne $synth) { $synth.Dispose() }
    if ($null -ne $sapi) { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($sapi) }
}
