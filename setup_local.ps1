#Requires -Version 5.1
[CmdletBinding()]
param(
    [string]$PythonPath = '',
    [switch]$DiagnosticsOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$script:Root = [IO.Path]::GetFullPath($PSScriptRoot).TrimEnd('\', '/')
$script:Runtime = Join-Path $script:Root 'runtime'
$script:VenvPython = Join-Path $script:Root '.venv\Scripts\python.exe'
$script:Requirements = Join-Path $script:Root 'requirements-local.txt'
$script:UIRequirements = Join-Path $script:Root 'requirements-ui.txt'
$script:LlamaDir = Join-Path $script:Runtime 'llama'
$script:VoskDir = Join-Path $script:Runtime 'vosk-model-small-es-0.42'
$script:ModelPath = Join-Path $script:Runtime 'models\model.gguf'
$script:EmbeddingsPath = Join-Path $script:Runtime 'models\embeddings\bge-m3-Q4_K_M.gguf'
$script:Utf8 = New-Object System.Text.UTF8Encoding($false)
$script:LockStream = $null
$script:Client = $null

# Published metadata verified on 2026-10-15. URLs and versions stay fixed on reruns.
$script:Llama = @{
    Name = 'llama.cpp b11669 (CPU x64)'
    Url = 'https://github.com/ggml-org/llama.cpp/releases/download/b11669/llama-b11669-bin-win-cpu-x64.zip'
    Bytes = [long]19537886
    Sha256 = '37b3efcf962847ca869745fd4ccf7f5e7e8dacfeff9fa3523b4ca8cdc66d632b'
    Path = Join-Path $script:Runtime 'downloads\llama-b11669-bin-win-cpu-x64.zip'
}
$script:Qwen = @{
    Name = 'Qwen2.5-1.5B-Instruct Q4_K_M'
    Url = 'https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf'
    Bytes = [long]1117320736
    Sha256 = '6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e'
    Path = $script:ModelPath
}
# Busqueda por significado (helio/significado.py). Opcional: sin el archivo, Helio busca solo por palabras.
$script:Embeddings = @{
    Name = 'bge-m3 Q4_K_M (busqueda por significado)'
    Url = 'https://huggingface.co/gpustack/bge-m3-GGUF/resolve/2d48f1737679ad900d5c26c5aad5410e9c70fdca/bge-m3-Q4_K_M.gguf'
    Bytes = [long]437778496
    Sha256 = '6d39681b26c61279ac1f82db35a04a05009e94c415b51c858ff571489a82fc06'
    Path = $script:EmbeddingsPath
}
$script:Vosk = @{
    Name = 'Vosk espanol pequeno 0.42'
    Url = 'https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip'
    Bytes = [long]39817833
    Sha256 = '' # Upstream does not publish a SHA256: do not invent one.
    Path = Join-Path $script:Runtime 'downloads\vosk-model-small-es-0.42.zip'
}

function Assert-LocalPath([string]$Path) {
    $full = [IO.Path]::GetFullPath($Path)
    if (-not $full.StartsWith($script:Root + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Ruta fuera de la carpeta del proyecto: $full"
    }
    $cursor = $full
    while ($cursor -ne $script:Root) {
        if (Test-Path -LiteralPath $cursor) {
            $item = Get-Item -LiteralPath $cursor -Force
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw "No se instala a traves de enlaces o uniones: $cursor"
            }
        }
        $cursor = [IO.Path]::GetDirectoryName($cursor)
    }
    return $full
}

function Remove-LocalPath([string]$Path) {
    $safe = Assert-LocalPath $Path
    if (Test-Path -LiteralPath $safe) {
        Remove-Item -LiteralPath $safe -Recurse -Force
    }
}

function Ensure-Directory([string]$Path) {
    $safe = Assert-LocalPath $Path
    [void][IO.Directory]::CreateDirectory($safe)
}

function Test-VerifiedFile([hashtable]$Artifact) {
    $safe = Assert-LocalPath $Artifact.Path
    if (-not (Test-Path -LiteralPath $safe -PathType Leaf)) { return $false }
    if ((Get-Item -LiteralPath $safe).Length -ne $Artifact.Bytes) { return $false }
    if ($Artifact.Sha256) {
        return (Get-FileHash -LiteralPath $safe -Algorithm SHA256).Hash -eq $Artifact.Sha256
    }
    return $true
}

function Get-VerifiedDownload([hashtable]$Artifact) {
    if (Test-VerifiedFile $Artifact) {
        Write-Host ("Reutilizando: " + $Artifact.Name)
        return
    }
    Ensure-Directory ([IO.Path]::GetDirectoryName($Artifact.Path))
    $partial = Assert-LocalPath ($Artifact.Path + '.part')
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        Remove-LocalPath $partial
        $response = $null; $inputStream = $null; $outputStream = $null
        try {
            Write-Host ("Descargando {0}: {1:N1} MB (intento {2}/3)" -f $Artifact.Name, ($Artifact.Bytes / 1MB), $attempt)
            $response = $script:Client.GetAsync($Artifact.Url, [Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
            [void]$response.EnsureSuccessStatusCode()
            $reported = $response.Content.Headers.ContentLength
            if ($null -ne $reported -and $reported -ne $Artifact.Bytes) {
                throw "El servidor informa un tamano distinto al publicado ($reported bytes)."
            }
            $inputStream = $response.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
            $outputStream = [IO.File]::Open($partial, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
            $buffer = New-Object byte[] (1024 * 1024)
            [long]$received = 0
            $timer = [Diagnostics.Stopwatch]::StartNew()
            while ($true) {
                $timeout = New-Object Threading.CancellationTokenSource
                try {
                    $timeout.CancelAfter(60000)
                    $count = $inputStream.ReadAsync($buffer, 0, $buffer.Length, $timeout.Token).GetAwaiter().GetResult()
                } finally { $timeout.Dispose() }
                if ($count -eq 0) { break }
                $received += $count
                if ($received -gt $Artifact.Bytes) { throw 'Descarga mayor que el tamano esperado.' }
                $outputStream.Write($buffer, 0, $count)
                if ($timer.ElapsedMilliseconds -ge 500) {
                    Write-Progress -Id 1 -Activity $Artifact.Name -Status ("{0:N1} / {1:N1} MB" -f ($received / 1MB), ($Artifact.Bytes / 1MB)) -PercentComplete ([int](100 * $received / $Artifact.Bytes))
                    $timer.Restart()
                }
            }
            $outputStream.Dispose(); $outputStream = $null
            $check = $Artifact.Clone(); $check.Path = $partial
            if (-not (Test-VerifiedFile $check)) { throw 'Tamano o SHA256 incorrecto; se descarto la descarga.' }
            if (Test-Path -LiteralPath $Artifact.Path) {
                [IO.File]::Replace($partial, $Artifact.Path, $null)
            } else {
                [IO.File]::Move($partial, $Artifact.Path)
            }
            Write-Progress -Id 1 -Activity $Artifact.Name -Completed
            return
        } catch {
            $failure = $_.Exception.Message
            if ($attempt -eq 3) { throw ("No se pudo descargar {0}: {1}. Revise Internet, DNS o proxy y ejecute de nuevo." -f $Artifact.Name, $failure) }
            Write-Warning ("Descarga interrumpida: $failure. Se reintentara.")
            Start-Sleep -Seconds (2 * $attempt)
        } finally {
            if ($null -ne $outputStream) { $outputStream.Dispose() }
            if ($null -ne $inputStream) { $inputStream.Dispose() }
            if ($null -ne $response) { $response.Dispose() }
        }
    }
}

function Test-InstalledArchive([hashtable]$Artifact, [string]$Destination) {
    $receiptPath = Join-Path (Assert-LocalPath $Destination) '.installed.json'
    if (-not (Test-Path -LiteralPath $receiptPath -PathType Leaf)) { return $false }
    try {
        $receipt = Get-Content -LiteralPath $receiptPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($receipt.url -ne $Artifact.Url -or $receipt.files.Count -eq 0) { return $false }
        foreach ($file in $receipt.files) {
            $path = Assert-LocalPath (Join-Path $Destination $file.path)
            if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return $false }
            if ((Get-Item -LiteralPath $path).Length -ne $file.bytes) { return $false }
            if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $file.sha256) { return $false }
        }
        return $true
    } catch { return $false }
}

function Install-Archive([hashtable]$Artifact, [string]$Destination, [string]$Kind) {
    if (Test-InstalledArchive $Artifact $Destination) {
        Write-Host ("Instalacion verificada: " + $Artifact.Name)
        return
    }
    Get-VerifiedDownload $Artifact
    $stage = Join-Path $script:Runtime ('.stage-' + [Guid]::NewGuid().ToString('N'))
    $backup = Assert-LocalPath ($Destination + '.previous-' + [Guid]::NewGuid().ToString('N'))
    Ensure-Directory $stage
    try {
        Write-Host ("Extrayendo y verificando: " + $Artifact.Name)
        $archive = [IO.Compression.ZipFile]::OpenRead($Artifact.Path)
        try {
            foreach ($entry in $archive.Entries) {
                $entryPath = [IO.Path]::GetFullPath((Join-Path $stage $entry.FullName))
                if (-not $entryPath.StartsWith($stage + '\', [StringComparison]::OrdinalIgnoreCase)) {
                    throw 'El ZIP contiene una ruta fuera de su carpeta temporal.'
                }
            }
        } finally { $archive.Dispose() }
        [IO.Compression.ZipFile]::ExtractToDirectory($Artifact.Path, $stage)
        if ($Kind -eq 'llama') {
            $servers = @(Get-ChildItem -LiteralPath $stage -Recurse -File -Filter 'llama-server.exe')
            if ($servers.Count -ne 1) { throw 'El ZIP no contiene un unico llama-server.exe.' }
            $source = $servers[0].Directory.FullName
            if (@(Get-ChildItem -LiteralPath $source -File -Filter '*.dll').Count -eq 0) { throw 'Faltan las DLL de llama.cpp.' }
        } else {
            $source = Join-Path $stage 'vosk-model-small-es-0.42'
            foreach ($required in @('am\final.mdl', 'conf\model.conf')) {
                if (-not (Test-Path -LiteralPath (Join-Path $source $required) -PathType Leaf)) { throw "Falta $required en el modelo Vosk." }
            }
        }
        $files = @(Get-ChildItem -LiteralPath $source -Recurse -File | ForEach-Object {
            @{ path = $_.FullName.Substring($source.Length + 1); bytes = $_.Length; sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant() }
        })
        $receipt = @{ name = $Artifact.Name; url = $Artifact.Url; archive_sha256 = (Get-FileHash -LiteralPath $Artifact.Path -Algorithm SHA256).Hash.ToLowerInvariant(); publisher_hash_available = [bool]$Artifact.Sha256; files = $files }
        [IO.File]::WriteAllText((Join-Path $source '.installed.json'), ($receipt | ConvertTo-Json -Depth 5), $script:Utf8)
        [void](Assert-LocalPath $source); [void](Assert-LocalPath $Destination)
        if (Test-Path -LiteralPath $Destination) { Move-Item -LiteralPath $Destination -Destination $backup }
        try { Move-Item -LiteralPath $source -Destination $Destination }
        catch {
            if (Test-Path -LiteralPath $backup) { Move-Item -LiteralPath $backup -Destination $Destination }
            throw
        }
        Remove-LocalPath $backup
    } finally { Remove-LocalPath $stage }
}

function Find-Python {
    $candidates = @()
    if ($PythonPath) { $candidates += $PythonPath }
    elseif (Test-Path -LiteralPath $script:VenvPython) { $candidates += $script:VenvPython }
    else {
        foreach ($candidate in @('python.exe', 'python3.exe')) {
            $command = Get-Command $candidate -ErrorAction SilentlyContinue
            if ($command) { $candidates += $command.Source }
        }
        $knownPython = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python314\python.exe'
        if (Test-Path -LiteralPath $knownPython) { $candidates += $knownPython }
    }
    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        try {
            $result = & $candidate -c 'import sys,struct,tkinter; assert sys.version_info[:2] == (3,14) and struct.calcsize(''P'') == 8; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0 -and $result) { return [string]@($result)[-1] }
        } catch { }
    }
    throw 'Se requiere Python 3.14 x64 con tkinter. Indique su python.exe con -PythonPath. No se instala Python ni se modifica PATH.'
}

function Test-PythonDependencies {
    if (-not (Test-Path -LiteralPath $script:VenvPython -PathType Leaf)) { return $false }
    $check = @'
import importlib.metadata as m, pathlib, re, sys
requirements = '\n'.join(pathlib.Path(p).read_text(encoding='utf-8-sig') for p in sys.argv[1:])
for name, version in re.findall(r'^([\w-]+)==([^\s]+)', requirements, re.M):
    try:
        if m.version(name) != version: sys.exit(1)
    except m.PackageNotFoundError: sys.exit(1)
import vosk, sounddevice, tkinter, webview
'@
    & $script:VenvPython -c $check $script:Requirements $script:UIRequirements 2>$null
    return $LASTEXITCODE -eq 0
}

try {
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) { throw 'Este instalador requiere Windows x64.' }
    [void](Assert-LocalPath $script:VenvPython)
    Write-Host 'Helio local - preparacion dentro de esta carpeta, sin administrador.'
    $python = Find-Python
    Write-Host "Python: $python"
    if ($DiagnosticsOnly) {
        $checks = [ordered]@{
            'Dependencias Python' = (Test-PythonDependencies)
            'Servidor llama.cpp' = (Test-InstalledArchive $script:Llama $script:LlamaDir)
            'Modelo Qwen SHA256' = (Test-VerifiedFile $script:Qwen)
            'Modelo de significado SHA256' = (Test-VerifiedFile $script:Embeddings)
            'Modelo Vosk' = (Test-InstalledArchive $script:Vosk $script:VoskDir)
        }
        foreach ($name in $checks.Keys) { Write-Host ("{0}: {1}" -f $name, $(if ($checks[$name]) { 'OK' } else { 'FALTA O REQUIERE REPARACION' })) }
        if ($checks.Values -contains $false) { exit 1 }
        Write-Host 'Diagnostico correcto. No se uso red ni se activo el microfono.'
        exit 0
    }
    Ensure-Directory $script:Runtime
    try { $script:LockStream = [IO.File]::Open((Join-Path $script:Runtime '.setup.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None) }
    catch { throw 'Hay otra instalacion abierta. Espere a que termine y vuelva a intentar.' }
    $hasDependencies = Test-PythonDependencies
    $hasModel = Test-VerifiedFile $script:Qwen
    $hasEmbeddings = Test-VerifiedFile $script:Embeddings
    $hasLlama = Test-InstalledArchive $script:Llama $script:LlamaDir
    $hasVosk = Test-InstalledArchive $script:Vosk $script:VoskDir
    [long]$needed = 256MB
    if (-not $hasDependencies) { $needed += 300MB }
    if (-not $hasModel) { $needed += $script:Qwen.Bytes }
    if (-not $hasEmbeddings) { $needed += $script:Embeddings.Bytes }
    if (-not $hasLlama) { $needed += 4 * $script:Llama.Bytes }
    if (-not $hasVosk) { $needed += 4 * $script:Vosk.Bytes }
    $drive = New-Object IO.DriveInfo([IO.Path]::GetPathRoot($script:Root))
    if ($drive.AvailableFreeSpace -lt $needed) {
        throw ("Espacio insuficiente: se necesitan aproximadamente {0:N2} GB libres y hay {1:N2} GB." -f ($needed / 1GB), ($drive.AvailableFreeSpace / 1GB))
    }
    Write-Host ('Espacio disponible: {0:N2} GB. Descargas principales: 1.62 GB decimales.' -f ($drive.AvailableFreeSpace / 1GB))
    if (-not (Test-Path -LiteralPath $script:VenvPython)) {
        Write-Host 'Creando .venv...'
        & $python -m venv (Join-Path $script:Root '.venv')
        if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear .venv. Revise su instalacion de Python.' }
    }
    if (-not $hasDependencies) {
        Write-Host 'Instalando paquetes Python con versiones y hashes fijados...'
        $bootstrap = 'https://files.pythonhosted.org/packages/95/9c/c510029fc6ef33a6275cd2c5d3cecd6613dfd6aa401d57c54f1c18852ccf/setuptools-84.0.0-py3-none-any.whl#sha256=51a52592b3b99e102b609654876bd65f19f999935166d1352678931132b0c670'
        & $script:VenvPython -m pip --isolated --disable-pip-version-check --no-cache-dir install --no-deps --retries 3 --timeout 60 $bootstrap
        if ($LASTEXITCODE -ne 0) { throw 'No se pudo preparar setuptools. Revise Internet, DNS o proxy.' }
        & $script:VenvPython -m pip --isolated --disable-pip-version-check --no-cache-dir install --index-url 'https://pypi.org/simple' --require-hashes --no-build-isolation --only-binary ':all:' --no-binary 'srt' --retries 3 --timeout 60 -r $script:Requirements
        if ($LASTEXITCODE -ne 0) { throw 'Fallaron las dependencias. Revise el mensaje de pip; este instalador usa CPython 3.14 x64.' }
        & $script:VenvPython -m pip --isolated --disable-pip-version-check --no-cache-dir install --index-url 'https://pypi.org/simple' --require-hashes --no-build-isolation --retries 3 --timeout 60 -r $script:UIRequirements
        if ($LASTEXITCODE -ne 0) { throw 'Fallaron las dependencias de la interfaz web.' }
    } else { Write-Host 'Dependencias Python ya verificadas.' }
    Add-Type -AssemblyName System.Net.Http
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $script:Client = New-Object Net.Http.HttpClient
    $script:Client.Timeout = [TimeSpan]::FromSeconds(60)
    $script:Client.DefaultRequestHeaders.UserAgent.ParseAdd('Helio-local-setup/1.0')
    Install-Archive $script:Llama $script:LlamaDir 'llama'
    Install-Archive $script:Vosk $script:VoskDir 'vosk'
    Get-VerifiedDownload $script:Qwen
    Ensure-Directory (Split-Path -Parent $script:EmbeddingsPath)
    Get-VerifiedDownload $script:Embeddings
    Write-Host 'Comprobando imports de voz y ventana; no se activa audio...'
    & $script:VenvPython -c 'import vosk, sounddevice, tkinter; print(''vosk, sounddevice y tkinter: OK'')'
    if ($LASTEXITCODE -ne 0) { throw 'Fallo la comprobacion de imports. Revise Python y las dependencias mostradas arriba.' }
    Write-Host 'Instalacion terminada. Abra Iniciar-Helio.vbs para usar Helio.'
    Write-Host 'El uso diario es local, sin Internet ni clave API. Mas ayuda: README-local.md.'
} catch {
    Write-Error ("Instalacion detenida: " + $_.Exception.Message) -ErrorAction Continue
    Write-Host 'Puede ejecutar de nuevo Instalar-Helio.cmd: se reutiliza lo ya verificado.'
    exit 1
} finally {
    Write-Progress -Id 1 -Activity 'Helio local' -Completed
    if ($null -ne $script:Client) { $script:Client.Dispose() }
    if ($null -ne $script:LockStream) { $script:LockStream.Dispose() }
}
