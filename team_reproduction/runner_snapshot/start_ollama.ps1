#requires -Version 7.4
<#
Portable Ollama server for this D: project. No installer, tray app, global
settings, PowerShell $HOME, HOME, or CODEX_HOME changes are used.

Pinned official release: v0.40.19, ollama-windows-amd64.zip
Archive SHA256: 0114b9f103d783b96f14390cf7f11d0fa360040b3ee9941f370fdee503cca308
https://github.com/ollama/ollama/releases/tag/v0.40.19
https://docs.ollama.com/windows

Windows Go os.UserHomeDir reads USERPROFILE. The child-only USERPROFILE
redirect places Ollama's .ollama/id_ed25519 keys on D: as well as its models.
https://github.com/ollama/ollama/blob/v0.40.19/cmd/cmd.go#L2134-L2192
https://github.com/golang/go/blob/master/src/os/file.go

Use -CheckOnly to inspect configuration without creating directories or
starting a process. Default launch disables GPUs. -UseGpu enables the local NVIDIA GPU after resource notice.
#>
[CmdletBinding()]
param([switch]$CheckOnly, [switch]$UseGpu, [ValidateRange(1,2)][int]$ParallelRequests=1)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$taskRoot = [System.IO.Path]::GetFullPath($PSScriptRoot)
if ([System.IO.Path]::GetPathRoot($taskRoot) -ine 'D:\') {
    throw 'This launcher must be kept on D: so its application writes remain on D:.'
}
$ollamaExe = Join-Path $taskRoot 'tools\ollama\ollama.exe'
$ollamaProfile = Join-Path $taskRoot 'ollama-home'
$ollamaModels = Join-Path $taskRoot 'models'
$ollamaTemp = Join-Path $taskRoot 'tmp'
$ollamaLogs = Join-Path $taskRoot 'logs'
$ollamaLocalAppData = Join-Path $ollamaProfile 'AppData\Local'
$ollamaAppData = Join-Path $ollamaProfile 'AppData\Roaming'
$ollamaBaseUrl = 'http://127.0.0.1:11434'

# Start-Process -Environment changes only the Ollama child and descendants.
# APPDATA/cache paths are included even though the standalone CLI has no GUI.
$childEnvironment = @{
    USERPROFILE = $ollamaProfile
    LOCALAPPDATA = $ollamaLocalAppData
    APPDATA = $ollamaAppData
    TEMP = $ollamaTemp
    TMP = $ollamaTemp
    OLLAMA_MODELS = $ollamaModels
    CUDA_CACHE_PATH = (Join-Path $taskRoot 'cache\cuda')
    OLLAMA_HOST = '127.0.0.1:11434'
    OLLAMA_NO_CLOUD = '1'
    OLLAMA_NOHISTORY = '1'
    OLLAMA_DEBUG_LOG_REQUESTS = '0'
    OLLAMA_VULKAN = '0'
    OLLAMA_IGPU_ENABLE = '0'
    OLLAMA_NUM_PARALLEL = [string]$ParallelRequests
    OLLAMA_MAX_LOADED_MODELS = '1'
    CUDA_VISIBLE_DEVICES = $(if ($UseGpu) { '0' } else { '-1' })
    ROCR_VISIBLE_DEVICES = '-1'
    HIP_VISIBLE_DEVICES = '-1'
    GGML_VK_VISIBLE_DEVICES = '-1'
}

if ($UseGpu) {
    $gpuLibraryRoot = Join-Path $taskRoot 'tools\ollama\lib\ollama'
    $gpuCudaRoot = Join-Path $gpuLibraryRoot 'cuda_v13'
    $childEnvironment['PATH'] = "$gpuLibraryRoot;$gpuCudaRoot;$env:PATH"
    $childEnvironment['GGML_BACKEND_PATH'] = Join-Path $gpuCudaRoot 'ggml-cuda.dll'
}

if ($CheckOnly) {
    [PSCustomObject]@{
        ExpectedVersion = '0.40.19'
        ArchiveSha256 = '0114b9f103d783b96f14390cf7f11d0fa360040b3ee9941f370fdee503cca308'
        Binary = $ollamaExe
        BinaryExists = Test-Path -LiteralPath $ollamaExe -PathType Leaf
        WorkingDirectory = $taskRoot
        BaseUrl = $ollamaBaseUrl
        LogDirectory = $ollamaLogs
        ChildEnvironment = $childEnvironment
        Started = $false
    }
    return
}

if (-not (Test-Path -LiteralPath $ollamaExe -PathType Leaf)) {
    throw "Ollama binary not found: $ollamaExe. Extract the verified portable archive there first."
}

# Never silently connect to, replace, or terminate an unrelated local server.
$portProbe = [System.Net.Sockets.TcpClient]::new()
try {
    $probeTask = $portProbe.ConnectAsync('127.0.0.1', 11434)
    $portInUse = $probeTask.Wait(500) -and $portProbe.Connected
} catch {
    $portInUse = $false
} finally {
    $portProbe.Dispose()
}
if ($portInUse) {
    throw 'Port 11434 is already in use. No additional Ollama server was started.'
}

foreach ($taskDirectory in @($ollamaProfile, $ollamaModels, $ollamaTemp,
        $ollamaLogs, $ollamaLocalAppData, $ollamaAppData)) {
    [System.IO.Directory]::CreateDirectory($taskDirectory) | Out-Null
}
$runStamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$stdoutLog = Join-Path $ollamaLogs "ollama-$runStamp.stdout.log"
$stderrLog = Join-Path $ollamaLogs "ollama-$runStamp.stderr.log"
$ollamaProcess = Start-Process -FilePath $ollamaExe -ArgumentList @('serve') `
    -WorkingDirectory $taskRoot -Environment $childEnvironment `
    -WindowStyle Hidden -RedirectStandardOutput $stdoutLog `
    -RedirectStandardError $stderrLog -PassThru

$launchState = [ordered]@{
    Pid = $ollamaProcess.Id
    StartedAt = [DateTimeOffset]::Now.ToString('o')
    Binary = $ollamaExe
    ExpectedVersion = '0.40.19'
    BaseUrl = $ollamaBaseUrl
    StdoutLog = $stdoutLog
    StderrLog = $stderrLog
    UserProfile = $ollamaProfile
    Models = $ollamaModels
    Temp = $ollamaTemp
}
$launchState | ConvertTo-Json -Depth 4 |
    Set-Content -LiteralPath (Join-Path $ollamaLogs 'ollama-process.json') -Encoding utf8

$ready = $false
$actualVersion = $null
$readyDeadline = [DateTime]::UtcNow.AddSeconds(30)
do {
    $ollamaProcess.Refresh()
    if ($ollamaProcess.HasExited) {
        throw "Ollama exited with code $($ollamaProcess.ExitCode). See $stderrLog"
    }
    try {
        $versionResponse = Invoke-RestMethod -Uri "$ollamaBaseUrl/api/version" `
            -Method Get -TimeoutSec 1 -NoProxy
        $actualVersion = $versionResponse.version
        $ready = -not [string]::IsNullOrWhiteSpace($actualVersion)
    } catch {
        Start-Sleep -Milliseconds 250
    }
} while (-not $ready -and [DateTime]::UtcNow -lt $readyDeadline)

if (-not $ready) {
    throw "Ollama process $($ollamaProcess.Id) has not reported ready. See $stderrLog"
}
if ($actualVersion -ne '0.40.19') {
    Write-Warning "Expected Ollama 0.40.19; server reports $actualVersion."
}
[PSCustomObject]@{
    Pid = $ollamaProcess.Id
    Version = $actualVersion
    BaseUrl = $ollamaBaseUrl
    StdoutLog = $stdoutLog
    StderrLog = $stderrLog
    UserProfile = $ollamaProfile
    Models = $ollamaModels
    Temp = $ollamaTemp
    Started = $true
}
