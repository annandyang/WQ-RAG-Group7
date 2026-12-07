#requires -Version 7.4
[CmdletBinding()]
param([ValidateSet('detect','index','explain','ablate','compare','evaluate','finalize','report')][string]$FromStage='report')
$ErrorActionPreference='Stop'
$baseline=if($env:WQRAG_LOCAL_BASELINE_HOME){$env:WQRAG_LOCAL_BASELINE_HOME}else{'D:\YXD\研究生\研一上\hrb\reproduction'}
$baseline=[IO.Path]::GetFullPath($baseline)
if([IO.Path]::GetPathRoot($baseline) -ne 'D:\'){throw 'The complete baseline must be on D:'}
$entry=Join-Path $baseline 'run_full_reproduction.ps1'
if(-not (Test-Path -LiteralPath $entry -PathType Leaf)){throw 'The original complete local baseline is unavailable; this Git package does not contain environments, model weights or raw data.'}
& $entry -FromStage $FromStage
