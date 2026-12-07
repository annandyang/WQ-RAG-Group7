#requires -Version 7.4
[CmdletBinding()]
param([ValidateSet('detect','index','explain','ablate','compare','evaluate','finalize','report')][string]$FromStage='detect')
$ErrorActionPreference='Stop'
$taskRoot=[IO.Path]::GetFullPath($PSScriptRoot)
if([IO.Path]::GetPathRoot($taskRoot) -ne 'D:\'){throw 'All work must stay on D:'}
Set-Location -LiteralPath $taskRoot
$runRoot=Join-Path $taskRoot 'runs\full_reproduction_20261202'
. (Join-Path $taskRoot 'env.ps1') -RunRoot $runRoot -CpuThreads 4
$env:HF_HUB_OFFLINE='1'
$env:WQRAG_GENERATION_WORKERS='2'
$env:OLLAMA_BASE_URL='http://127.0.0.1:11434'
$gpuPython=Join-Path $taskRoot '.venv-gpu\Scripts\python.exe'
$cpuPython=Join-Path $taskRoot '.venv\Scripts\python.exe'
$stages=@('detect','index','explain','ablate','compare','evaluate','finalize','report')
$begin=[Array]::IndexOf($stages,$FromStage)
$stamp=[DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ')
$state=[ordered]@{started_utc=[DateTime]::UtcNow.ToString('o');completed=$false;from_stage=$FromStage;stages=@();run_root=$runRoot;innovation_implemented=$false}
$statePath=Join-Path $runRoot 'provenance\orchestration_status.json'
$startedOwnServer=$false
function Save-State { $state|ConvertTo-Json -Depth 12|Set-Content -LiteralPath $statePath -Encoding utf8 }
function New-NativeShutdownWarning([int]$initialExit,[int]$replayExit,$cpuProof,$gpuProof,[string]$runStamp){
    # Read evidence only. This function never writes or launches another process.
    $history=@()
    foreach($file in @(Get-ChildItem -LiteralPath (Join-Path $runRoot 'provenance') -Filter 'cpu_weight_forward_verification.initial_strict_failed_*.json' -File -ErrorAction SilentlyContinue)){
        try{
            $old=Get-Content -LiteralPath $file.FullName -Raw | ConvertFrom-Json
            $valid=$old.status -eq 'failed' -and $old.rtol -eq 1e-4 -and $old.atol -eq 1e-6 -and
                $null -ne $old.observed_worker_exit_code -and $old.observed_worker_exit_code -ne 0 -and
                $old.error -like '*CPU/GPU test scores outside tolerance*'
            $matchingHelpers=@(Get-ChildItem -LiteralPath (Join-Path $runRoot 'provenance') -Filter 'verify_detector_artifacts.initial_strict_*.py' -File -ErrorAction SilentlyContinue |
                Where-Object{(Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant() -eq $old.helper_sha256})
            $history+=,[ordered]@{path=$file.FullName;sha256=(Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant();
                failure_record_verified=[bool]$valid;status=$old.status;observed_worker_exit_code=$old.observed_worker_exit_code;
                rtol=$old.rtol;atol=$old.atol;matching_historical_helper_source_available=($matchingHelpers.Count -gt 0)}
        }catch{
            $history+=,[ordered]@{path=$file.FullName;failure_record_verified=$false;error=$_.Exception.Message}
        }
    }
    $initialFailurePreserved=$history.Count -gt 0 -and @($history|Where-Object{-not $_.failure_record_verified}).Count -eq 0
    $cpuInventory=@{};$gpuInventory=@{};$inputsCurrent=$true
    foreach($item in $cpuProof.artifact_hashes){$cpuInventory[$item.path.Replace('\','/')]=$item}
    foreach($item in $gpuProof.artifact_hashes){$gpuInventory[$item.path.Replace('\','/')]=$item}
    $sameInputs=$cpuInventory.Count -eq 24 -and $gpuInventory.Count -eq 24 -and
        @($cpuProof.artifact_hashes).Count -eq 24 -and @($gpuProof.artifact_hashes).Count -eq 24
    foreach($relative in $cpuInventory.Keys){
        $item=$cpuInventory[$relative];$other=$gpuInventory[$relative]
        if($null -eq $other -or $item.sha256 -ne $other.sha256 -or $item.bytes -ne $other.bytes){$sameInputs=$false}
        $artifact=[IO.Path]::GetFullPath((Join-Path $runRoot $relative))
        $inside=$artifact.StartsWith([IO.Path]::GetFullPath($runRoot)+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)
        if(-not $inside -or -not (Test-Path -LiteralPath $artifact -PathType Leaf)){$inputsCurrent=$false;continue}
        if((Get-Item -LiteralPath $artifact).Length -ne $item.bytes -or
           (Get-FileHash -LiteralPath $artifact -Algorithm SHA256).Hash.ToLowerInvariant() -ne $item.sha256){$inputsCurrent=$false}
    }
    $gpuRecords=@($gpuProof.model_records)
    $gpuPassed=$gpuProof.status -eq 'verified' -and $gpuProof.models_verified -eq 8 -and
        $gpuProof.parent_observed_exit_code -eq 0 -and $gpuProof.observed_worker_exit_code -eq 0 -and
        $gpuRecords.Count -eq 8 -and @($gpuRecords|Where-Object{-not $_.allclose}).Count -eq 0 -and
        $gpuProof.all_input_hashes_unchanged -eq $true
    $gpuExact=$gpuPassed -and $gpuProof.all_gpu_score_arrays_bitwise_equal -eq $true -and
        @($gpuRecords|Where-Object{$_.array_equal -ne $true -or $_.max_absolute_difference -ne 0 -or $_.max_relative_difference -ne 0}).Count -eq 0
    $cpuDecisions=$cpuProof.observed_worker_exit_code -eq 0 -and $cpuProof.metrics_verified -eq 16 -and
        $cpuProof.classification_exact_models -eq 8 -and $cpuProof.classification_disagreement_windows -eq 0 -and $cpuProof.sanity_checks_passed -eq $true
    return [ordered]@{
        verification_policy_version=2
        initial_training_exit_code=$initialExit;hex_code=('0x'+([int64]$initialExit -band 4294967295).ToString('X8'))
        all_detector_artifacts_persisted_before_exit=[bool]($sameInputs -and $inputsCurrent -and $gpuPassed -and $cpuDecisions)
        native_cause_resolved=$false;checkpoint_replay_exit_code=$replayExit
        initial_log="provenance\stage_detect_${runStamp}.log"
        checkpoint_replay_log="provenance\detect_checkpoint_replay_${runStamp}.log"
        independent_cpu_weight_verification_required=$false
        cpu_decision_verification_required=$true;cpu_continuous_score_equivalence_claimed=$false
        gpu_saved_weight_replay_passed=[bool]$gpuPassed
        gpu_replay_all_eight_exact_zero_difference=[bool]$gpuExact
        gpu_replay_parent_observed_exit_code=$gpuProof.parent_observed_exit_code
        cpu_independent_classification_exact_models=$cpuProof.classification_exact_models
        cpu_continuous_scores_pass_original_strict_tolerance=[bool]$cpuProof.strict_numeric_tolerance_passed
        cpu_worker_observed_exit_code=$cpuProof.observed_worker_exit_code
        strict_initial_cpu_proof_preserved=[bool]$initialFailurePreserved
        strict_initial_cpu_proof_evidence=$history
        historical_failure_json_preservation_is_not_historical_helper_identity=$true
        independent_cpu_decisions_and_saved_metrics_verified=[bool]$cpuDecisions
        independent_strict_gpu_score_verification_passed=[bool]$gpuPassed
        matching_artifact_hash_count=$(if($sameInputs){$cpuInventory.Count}else{0})
        proof_artifact_hashes_current=[bool]$inputsCurrent
        cpu_proof='provenance\cpu_weight_forward_verification.json'
        gpu_proof='provenance\gpu_weight_forward_verification.json'
    }
}
# Archive the previous run/resume state before the first write of this invocation.
$historyRoot=Join-Path $runRoot 'provenance\orchestration_history'
[IO.Directory]::CreateDirectory($historyRoot) | Out-Null
if(Test-Path -LiteralPath $statePath){
    try{
        $previousState=Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
        $previousStarted=[DateTimeOffset]$previousState.started_utc
        $historyStamp=$previousStarted.ToUniversalTime().ToString('yyyyMMddTHHmmssfffffffZ')
    }catch{
        $historyStamp=(Get-Item -LiteralPath $statePath).LastWriteTimeUtc.ToString('yyyyMMddTHHmmssfffffffZ')
    }
    $archiveBase='orchestration_'+$historyStamp
    $archivePath=Join-Path $historyRoot ($archiveBase+'.json')
    if(Test-Path -LiteralPath $archivePath){
        $archiveBase+='_'+[Guid]::NewGuid().ToString('N').Substring(0,8)
        $archivePath=Join-Path $historyRoot ($archiveBase+'.json')
    }
    Copy-Item -LiteralPath $statePath -Destination $archivePath
    $state.resumed_from_state_archive=$archivePath
    $state.resumed_from_state_sha256=(Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant()
    $state.previous_proof_archives=@()
    foreach($proofName in @('native_shutdown_warning.json','cpu_weight_forward_verification.json','gpu_weight_forward_verification.json','native_runtime_diagnosis.json')){
        $priorProof=Join-Path $runRoot ('provenance\'+$proofName)
        if(Test-Path -LiteralPath $priorProof){
            $proofArchive=Join-Path $historyRoot ($archiveBase+'.'+$proofName)
            Copy-Item -LiteralPath $priorProof -Destination $proofArchive
            $state.previous_proof_archives+=,$proofArchive
        }
    }
}
Save-State
function Invoke-Stage([string]$name,[string]$python,[string[]]$arguments){
    $entry=[ordered]@{stage=$name;started_utc=[DateTime]::UtcNow.ToString('o');command=@($python)+$arguments;status='running'}
    $state.stages+=,$entry;Save-State
    try{
    Write-Output ("Running original reproduction stage: "+$name)
    & $python @arguments 2>&1|Tee-Object -FilePath (Join-Path $runRoot "provenance\stage_${name}_${stamp}.log")
    $entry.exit_code=$LASTEXITCODE
    if($name -eq 'detect' -and $entry.exit_code -in @(0,-1073740791)){
        $initialDetectExit=$entry.exit_code
        if($initialDetectExit -eq -1073740791){
            $entry.initial_native_exit_code=$initialDetectExit
            $entry.native_warning='0xC0000409 after training; no cause-resolution claim'
            Save-State
        }
        & $cpuPython (Join-Path $taskRoot 'verify_detector_artifacts.py') --run-root $runRoot 2>&1 |
            Tee-Object -FilePath (Join-Path $runRoot "provenance\cpu_forward_${stamp}.log")
        if($LASTEXITCODE -ne 0){throw 'Independent CPU decision and saved-metric verification failed'}
        $cpuProof=Get-Content -LiteralPath (Join-Path $runRoot 'provenance\cpu_weight_forward_verification.json') -Raw | ConvertFrom-Json
        if($cpuProof.observed_worker_exit_code -ne 0 -or $cpuProof.metrics_verified -ne 16 -or
           $cpuProof.classification_exact_models -ne 8 -or $cpuProof.classification_disagreement_windows -ne 0 -or
           -not $cpuProof.sanity_checks_passed){
            throw 'CPU proof does not establish normal process exit, sixteen saved metrics, and eight exact decision arrays'
        }
        & $gpuPython (Join-Path $taskRoot 'verify_gpu_detector_artifacts.py') --run-root $runRoot 2>&1 |
            Tee-Object -FilePath (Join-Path $runRoot "provenance\gpu_forward_${stamp}.log")
        if($LASTEXITCODE -ne 0){throw 'Independent strict same-GPU score verification failed'}
        $gpuProof=Get-Content -LiteralPath (Join-Path $runRoot 'provenance\gpu_weight_forward_verification.json') -Raw | ConvertFrom-Json
        if($gpuProof.status -ne 'verified' -or $gpuProof.observed_worker_exit_code -ne 0 -or
           $gpuProof.models_verified -ne 8 -or $gpuProof.classification_disagreement_windows -ne 0 -or
           -not $gpuProof.all_input_hashes_unchanged){
            throw 'GPU proof does not establish normal process exit and eight strict score matches'
        }
        $cpuHashes=@{}
        foreach($item in $cpuProof.artifact_hashes){$cpuHashes[$item.path.Replace('\','/')]=$item.sha256}
        $gpuHashes=@{}
        foreach($item in $gpuProof.artifact_hashes){$gpuHashes[$item.path.Replace('\','/')]=$item.sha256}
        if($cpuHashes.Count -ne 24 -or $gpuHashes.Count -ne 24){throw 'Expected the same twenty-four input artifact hashes in both proofs'}
        foreach($path in $cpuHashes.Keys){
            if(-not $gpuHashes.ContainsKey($path) -or $gpuHashes[$path] -ne $cpuHashes[$path]){
                throw "CPU/GPU artifact snapshot mismatch: $path"
            }
        }
        $entry.independent_cpu_decisions_and_saved_metrics_verified=$true
        $entry.cpu_continuous_score_equivalence_claimed=$false
        $entry.cpu_strict_numeric_tolerance_passed=[bool]$cpuProof.strict_numeric_tolerance_passed
        $entry.independent_strict_gpu_score_verification_passed=$true
        $entry.matching_artifact_hash_count=24
        if($initialDetectExit -eq -1073740791){
            & $python @arguments 2>&1 | Tee-Object -FilePath (Join-Path $runRoot "provenance\detect_checkpoint_replay_${stamp}.log")
            $entry.exit_code=$LASTEXITCODE
            $warn=New-NativeShutdownWarning $initialDetectExit $entry.exit_code $cpuProof $gpuProof $stamp
            $warn | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $runRoot 'provenance\native_shutdown_warning.json') -Encoding utf8
        }
    }
    $entry.finished_utc=[DateTime]::UtcNow.ToString('o')
    $entry.status=if($entry.exit_code -eq 0 -and $entry.Contains('initial_native_exit_code')){'complete_with_native_shutdown_warning'}elseif($entry.exit_code -eq 0){'complete'}else{'failed'};Save-State
    if($entry.exit_code -ne 0){throw "Stage $name exited $($entry.exit_code); completed checkpoints were preserved."}
    }catch{
        $entry.finished_utc=[DateTime]::UtcNow.ToString('o')
        $entry.status='failed'
        $entry.error=$_.Exception.Message
        Save-State
        throw
    }

}
try{
    for($i=$begin;$i -lt $stages.Length;$i++){
        $stage=$stages[$i]
        if($stage -in @('explain','ablate','compare') -and -not $startedOwnServer){
            $launch=& (Join-Path $taskRoot 'start_ollama.ps1') -UseGpu -ParallelRequests 2
            $startedOwnServer=$true
            $launch|ConvertTo-Json -Depth 5|Set-Content -LiteralPath (Join-Path $runRoot 'provenance\ollama_launch.json') -Encoding utf8
        }
        if($stage -eq 'detect'){Invoke-Stage $stage $gpuPython @('-X','faulthandler',(Join-Path $taskRoot 'full_reproduction.py'),'detect')}
        elseif($stage -eq 'finalize'){Invoke-Stage $stage $cpuPython @((Join-Path $taskRoot 'finalize_full_reproduction.py'))}
        elseif($stage -eq 'report'){Invoke-Stage $stage $cpuPython @((Join-Path $taskRoot 'write_final_reproduction_report.py'))}
        else{Invoke-Stage $stage $cpuPython @((Join-Path $taskRoot 'full_reproduction.py'),$stage)}
    }
    $state.completed=$true;$state.finished_utc=[DateTime]::UtcNow.ToString('o');Save-State
}finally{
    if($startedOwnServer){
        try{
            $models=(Invoke-RestMethod -Uri "$env:OLLAMA_BASE_URL/api/ps" -TimeoutSec 10 -NoProxy).models
            foreach($model in $models){
                $body=@{model=$model.name;keep_alive=0}|ConvertTo-Json
                Invoke-RestMethod -Uri "$env:OLLAMA_BASE_URL/api/generate" -Method Post -Body $body -ContentType 'application/json' -TimeoutSec 30 -NoProxy|Out-Null
            }
            $processState=Get-Content -LiteralPath (Join-Path $taskRoot 'logs\ollama-process.json') -Raw|ConvertFrom-Json
            $proc=Get-Process -Id $processState.Pid -ErrorAction Stop
            if([IO.Path]::GetFullPath($proc.Path) -ne [IO.Path]::GetFullPath($processState.Binary)){throw 'Ollama process identity changed; refusing termination'}
            Stop-Process -Id $proc.Id -ErrorAction Stop
            $state.ollama_cleaned_up=$true
        }catch{$state.cleanup_error=$_.Exception.Message}
        Save-State
    }
}
