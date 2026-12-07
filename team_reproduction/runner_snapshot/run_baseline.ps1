# Runs the unchanged upstream detector baseline. No package installation.
# Full range: .\run_baseline.ps1
# Quick range + 2 epochs: .\run_baseline.ps1 -Quick
# Custom: .\run_baseline.ps1 -StartDate 2024-01-01 -EndDate 2024-06-30 -Epochs 5
# Read-only preview while dependencies are being installed: .\run_baseline.ps1 -PlanOnly
[CmdletBinding()]
param(
    [ValidateSet('14211010', '01646500', '11447650')][string]$Station = '14211010',
    [string]$StartDate = '2021-01-01',
    [string]$EndDate = '2024-12-31',
    [ValidateRange(1, 10000)][int]$Epochs = 100,
    [ValidateRange(1, 64)][int]$CpuThreads = 4,
    [string]$RunRoot = '',
    [switch]$Quick,
    [switch]$SkipDownload,
    [switch]$PlanOnly
)
$ErrorActionPreference = 'Stop'
$wqReproductionRoot = [IO.Path]::GetFullPath($PSScriptRoot)
if ([IO.Path]::GetPathRoot($wqReproductionRoot) -ne 'D:\') {
    throw 'This support script must be stored on drive D:.'
}
if ($Quick) {
    if (-not $PSBoundParameters.ContainsKey('StartDate')) { $StartDate = '2024-01-01' }
    if (-not $PSBoundParameters.ContainsKey('EndDate')) { $EndDate = '2024-03-31' }
    if (-not $PSBoundParameters.ContainsKey('Epochs')) { $Epochs = 2 }
}
$wqStart = [datetime]::ParseExact($StartDate, 'yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture)
$wqEnd = [datetime]::ParseExact($EndDate, 'yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture)
if ($wqStart -gt $wqEnd) { throw 'StartDate must not be later than EndDate.' }
if (-not $RunRoot) {
    $RunRoot = Join-Path $wqReproductionRoot ("runs\baseline_{0}_{1}_{2}_e{3}" -f $Station, $StartDate, $EndDate, $Epochs)
}
$wqRunRoot = [IO.Path]::GetFullPath($RunRoot)
if ([IO.Path]::GetPathRoot($wqRunRoot) -ne 'D:\') { throw 'RunRoot must be on drive D:.' }
$wqSourceRoot = Join-Path $wqReproductionRoot 'source\WQ-RAG-master'
$wqPython = Join-Path $wqReproductionRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $wqPython -PathType Leaf)) { throw "Missing existing virtual environment: $wqPython" }
if (-not (Test-Path -LiteralPath $wqSourceRoot -PathType Container)) { throw "Missing source: $wqSourceRoot" }
$wqRawFile = Join-Path $wqRunRoot "data\raw\station_$Station.csv"
$wqDownloadRequest = Join-Path $wqRunRoot 'download_request.json'
$wqPlan = [ordered]@{
    station = $Station; start_date = $StartDate; end_date = $EndDate
    max_epochs = $Epochs; cpu_threads = $CpuThreads
    source = $wqSourceRoot; python = $wqPython; output_root = $wqRunRoot
    raw_file = $wqRawFile; download = (-not $SkipDownload -and -not (Test-Path -LiteralPath $wqRawFile))
    detector_models = @('PatchTST', 'LSTM-AE', 'IF', 'OC-SVM')
    source_commit_sha = 'a844eeac24de096ee065ec682b517ebb1e2cd82d'
}
if ($PlanOnly) {
    $wqPlan | ConvertTo-Json -Depth 5
    return
}

. (Join-Path $wqReproductionRoot 'env.ps1') -ReproductionRoot $wqReproductionRoot -RunRoot $wqRunRoot -CpuThreads $CpuThreads
$wqLogRoot = Join-Path $wqRunRoot 'logs'
[IO.Directory]::CreateDirectory($wqLogRoot) | Out-Null
$wqRunTag = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffZ')
$wqLogFile = Join-Path $wqLogRoot "baseline_$wqRunTag.log"
$wqUtf8 = [Text.UTF8Encoding]::new($false)

function Write-BaselineLog {
    param([string]$Message)
    ("[{0}] {1}" -f (Get-Date).ToUniversalTime().ToString('o'), $Message) |
        Tee-Object -FilePath $wqLogFile -Append
}
function Get-BaselineBlobSha {
    param([string]$Path)
    $wqBytes = [IO.File]::ReadAllBytes($Path)
    $wqHeader = [Text.Encoding]::ASCII.GetBytes("blob $($wqBytes.Length)" + [char]0)
    $wqPayload = [byte[]]::new($wqHeader.Length + $wqBytes.Length)
    [Array]::Copy($wqHeader, 0, $wqPayload, 0, $wqHeader.Length)
    [Array]::Copy($wqBytes, 0, $wqPayload, $wqHeader.Length, $wqBytes.Length)
    $wqHasher = [Security.Cryptography.SHA1]::Create()
    try {
        [BitConverter]::ToString($wqHasher.ComputeHash($wqPayload)).Replace('-', '').ToLowerInvariant()
    } finally {
        $wqHasher.Dispose()
    }
}
function Invoke-BaselinePython {
    param([string]$Stage, [string[]]$Arguments)
    Write-BaselineLog ("Stage {0}: python {1}" -f $Stage, ($Arguments -join ' '))
    $wqPriorPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        & $wqPython @Arguments 2>&1 | Tee-Object -FilePath $wqLogFile -Append
        $wqExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $wqPriorPreference
    }
    if ($wqExitCode -ne 0) { throw "Stage '$Stage' exited with code $wqExitCode. See $wqLogFile" }
}

Write-BaselineLog 'Checking every tracked upstream file against the verified GitHub blob manifest.'
$wqManifest = Get-Content -Raw -LiteralPath (Join-Path $wqReproductionRoot 'source_tree_manifest.json') | ConvertFrom-Json
$wqBlobCount = 0
foreach ($wqEntry in $wqManifest.entries) {
    if ($wqEntry.type -ne 'blob') { continue }
    $wqTrackedFile = Join-Path $wqSourceRoot $wqEntry.path
    if (-not (Test-Path -LiteralPath $wqTrackedFile -PathType Leaf)) { throw "Missing upstream file: $($wqEntry.path)" }
    if ((Get-BaselineBlobSha $wqTrackedFile) -ne $wqEntry.sha) { throw "Upstream file differs from verified commit: $($wqEntry.path)" }
    $wqBlobCount++
}
Write-BaselineLog "Verified $wqBlobCount unchanged upstream files."

# Copy only missing KB files. Existing KB content and all existing raw data remain in place.
$wqKbSource = Join-Path $wqSourceRoot 'knowledge_base'
$wqKbTarget = Join-Path $wqRunRoot 'knowledge_base'
foreach ($wqFile in Get-ChildItem -LiteralPath $wqKbSource -File -Recurse) {
    $wqRelative = $wqFile.FullName.Substring($wqKbSource.Length).TrimStart('\', '/')
    $wqDestination = Join-Path $wqKbTarget $wqRelative
    if (-not (Test-Path -LiteralPath $wqDestination)) {
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($wqDestination)) | Out-Null
        Copy-Item -LiteralPath $wqFile.FullName -Destination $wqDestination
    }
}
$wqRequest = [ordered]@{
    requested_at_utc = (Get-Date).ToUniversalTime().ToString('o')
    plan = $wqPlan
    source_manifest_equal_private_and_canonical = $true
    verified_source_blob_count = $wqBlobCount
    source_provenance_file = (Join-Path $wqReproductionRoot 'source_provenance.json')
    log_file = $wqLogFile
}
[IO.File]::WriteAllText((Join-Path $wqLogRoot "request_$wqRunTag.json"), ($wqRequest | ConvertTo-Json -Depth 7), $wqUtf8)

$wqFreezeFile = Join-Path $wqLogRoot "pip_freeze_$wqRunTag.txt"
Write-BaselineLog "Capturing installed versions: $wqFreezeFile"
& $wqPython -m pip freeze --all 2>&1 | Tee-Object -FilePath $wqFreezeFile | Tee-Object -FilePath $wqLogFile -Append
if ($LASTEXITCODE -ne 0) { throw "pip freeze failed. See $wqLogFile" }
Copy-Item -LiteralPath (Join-Path $wqReproductionRoot 'source_provenance.json') -Destination (Join-Path $wqLogRoot "source_provenance_$wqRunTag.json")

if (Test-Path -LiteralPath $wqRawFile) {
    if (Test-Path -LiteralPath $wqDownloadRequest) {
        $wqOldRequest = Get-Content -Raw -LiteralPath $wqDownloadRequest | ConvertFrom-Json
        if ($wqOldRequest.station -ne $Station -or $wqOldRequest.start_date -ne $StartDate -or $wqOldRequest.end_date -ne $EndDate) {
            throw 'Existing raw data were requested with a different station/date range. Choose a new RunRoot.'
        }
    }
    Write-BaselineLog "Reusing existing raw CSV without overwriting it: $wqRawFile"
} elseif ($SkipDownload) {
    throw "SkipDownload requested, but raw file is missing: $wqRawFile"
} else {
    Invoke-BaselinePython -Stage 'download' -Arguments @(
        (Join-Path $wqSourceRoot 'scripts\01_download_data.py'), '--station', $Station,
        '--start', $StartDate, '--end', $EndDate
    )
    if (-not (Test-Path -LiteralPath $wqRawFile -PathType Leaf)) { throw "Downloader did not create: $wqRawFile" }
    $wqDownloadMetadata = [ordered]@{
        station = $Station; start_date = $StartDate; end_date = $EndDate
        recorded_at_utc = (Get-Date).ToUniversalTime().ToString('o')
        raw_sha256 = (Get-FileHash -LiteralPath $wqRawFile -Algorithm SHA256).Hash.ToLowerInvariant()
        coverage_note = 'Requested dates; upstream may skip failed/empty monthly responses. Inspect data coverage before drawing conclusions.'
    }
    [IO.File]::WriteAllText($wqDownloadRequest, ($wqDownloadMetadata | ConvertTo-Json -Depth 4), $wqUtf8)
}
Invoke-BaselinePython -Stage 'preprocess-and-train' -Arguments @(
    (Join-Path $wqSourceRoot 'scripts\03_train_detectors.py'), '--station', $Station,
    '--epochs', [string]$Epochs, '--models', 'PatchTST', 'LSTM-AE', 'IF', 'OC-SVM'
)
Write-BaselineLog "Detector baseline completed. Fresh outputs: $(Join-Path $wqRunRoot 'results')"
Write-BaselineLog 'LLM stages and published-table figure reconstruction are separate from this detector run.'
