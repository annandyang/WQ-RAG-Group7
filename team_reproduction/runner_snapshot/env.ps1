# Dot-source this file to configure only the current PowerShell process.
# Example: . .\env.ps1 -RunRoot 'D:\...\reproduction\runs\baseline'
[CmdletBinding()]
param(
    [string]$ReproductionRoot = $PSScriptRoot,
    [string]$RunRoot = '',
    [ValidateRange(1, 64)][int]$CpuThreads = 4
)

$wqReproductionRoot = [IO.Path]::GetFullPath($ReproductionRoot)
if ([IO.Path]::GetPathRoot($wqReproductionRoot) -ne 'D:\') {
    throw 'ReproductionRoot must be on drive D:.'
}
$wqSourceRoot = Join-Path $wqReproductionRoot 'source\WQ-RAG-master'
$wqVenvRoot = Join-Path $wqReproductionRoot '.venv'
if (-not (Test-Path -LiteralPath $wqSourceRoot -PathType Container)) {
    throw "Missing source directory: $wqSourceRoot"
}
if (-not $RunRoot) {
    $RunRoot = Join-Path $wqReproductionRoot 'runs\baseline'
}
$wqRunRoot = [IO.Path]::GetFullPath($RunRoot)
if ([IO.Path]::GetPathRoot($wqRunRoot) -ne 'D:\') {
    throw 'RunRoot must be on drive D:.'
}

$wqCacheRoot = Join-Path $wqReproductionRoot 'cache'
$wqTempRoot = Join-Path $wqReproductionRoot 'tmp'
$wqPathSettings = [ordered]@{
    TEMP = $wqTempRoot
    TMP = $wqTempRoot
    TMPDIR = $wqTempRoot
    PIP_CACHE_DIR = (Join-Path $wqCacheRoot 'pip')
    UV_CACHE_DIR = (Join-Path $wqCacheRoot 'uv')
    HF_HOME = (Join-Path $wqCacheRoot 'huggingface')
    HF_HUB_CACHE = (Join-Path $wqCacheRoot 'huggingface\hub')
    HUGGINGFACE_HUB_CACHE = (Join-Path $wqCacheRoot 'huggingface\hub')
    HF_ASSETS_CACHE = (Join-Path $wqCacheRoot 'huggingface\assets')
    HF_DATASETS_CACHE = (Join-Path $wqCacheRoot 'huggingface\datasets')
    TRANSFORMERS_CACHE = (Join-Path $wqCacheRoot 'huggingface\transformers')
    SENTENCE_TRANSFORMERS_HOME = (Join-Path $wqCacheRoot 'sentence-transformers')
    TORCH_HOME = (Join-Path $wqCacheRoot 'torch')
    TORCH_EXTENSIONS_DIR = (Join-Path $wqCacheRoot 'torch-extensions')
    CUDA_CACHE_PATH = (Join-Path $wqCacheRoot 'cuda')
    TRITON_CACHE_DIR = (Join-Path $wqCacheRoot 'triton')
    MPLCONFIGDIR = (Join-Path $wqCacheRoot 'matplotlib')
    XDG_CACHE_HOME = (Join-Path $wqCacheRoot 'xdg')
    NUMBA_CACHE_DIR = (Join-Path $wqCacheRoot 'numba')
    PYTHONPYCACHEPREFIX = (Join-Path $wqCacheRoot 'pycache')
    PYTHONUSERBASE = (Join-Path $wqCacheRoot 'python-user')
    OLLAMA_MODELS = (Join-Path $wqReproductionRoot 'models')
    JOBLIB_TEMP_FOLDER = (Join-Path $wqTempRoot 'joblib')
    DASK_TEMPORARY_DIRECTORY = (Join-Path $wqTempRoot 'dask')
    WQRAG_ROOT = $wqRunRoot
}
foreach ($wqEntry in $wqPathSettings.GetEnumerator()) {
    [IO.Directory]::CreateDirectory($wqEntry.Value) | Out-Null
    [Environment]::SetEnvironmentVariable($wqEntry.Key, $wqEntry.Value, 'Process')
}
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONNOUSERSITE = '1'
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
$env:HF_HUB_DISABLE_TELEMETRY = '1'
$env:ANONYMIZED_TELEMETRY = 'False'
$env:PYTHONPATH = $wqSourceRoot
$env:VIRTUAL_ENV = $wqVenvRoot
$wqScriptsPath = Join-Path $wqVenvRoot 'Scripts'
if (($env:PATH -split ';') -notcontains $wqScriptsPath) {
    $env:PATH = "$wqScriptsPath;$env:PATH"
}
foreach ($wqThreadVariable in @(
    'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS',
    'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'
)) {
    [Environment]::SetEnvironmentVariable($wqThreadVariable, [string]$CpuThreads, 'Process')
}
$OutputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
