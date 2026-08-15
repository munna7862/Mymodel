# ============================================================================
# Sprint 13: 4-bit QLoRA Training Pipeline PowerShell Runner (RTX 3050 6GB)
# ============================================================================

[CmdletBinding()]
param (
    [string]$DatasetPath = "",
    [string]$CandidateId = "",
    [string]$BaseModel = "cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
    [string]$OutputDir = "models/candidates",
    [int]$MaxSteps = 50,
    [int]$MicroBatchSize = 1,
    [int]$GradAccum = 8,
    [int]$SeqLen = 1024,
    [int]$LoraR = 8,
    [int]$LoraAlpha = 16,
    [double]$LoraDropout = 0.05,
    [double]$LearningRate = 0.0002,
    [string]$ResumeFromCheckpoint = "",
    [switch]$DryRun,
    [int]$SmokeSamples = 50
)

$ErrorActionPreference = "Stop"

Write-Host "============================================================================" -ForegroundColor Cyan
Write-Host " Nova 4-bit QLoRA Training Pipeline Runner (Windows / RTX 3050 6GB)" -ForegroundColor Cyan
Write-Host "============================================================================" -ForegroundColor Cyan

# Locate Python in workspace venv or system
$VenvPython = Join-Path $PSScriptRoot "..\.venv\Scripts\python.exe"
if (Test-Path $VenvPython) {
    $PythonExe = (Resolve-Path $VenvPython).Path
    Write-Host "[ENV] Using virtual environment Python: $PythonExe" -ForegroundColor DarkGray
} else {
    $PythonExe = "python"
    Write-Host "[ENV] Using default system Python: $PythonExe" -ForegroundColor DarkGray
}

$ScriptPath = Join-Path $PSScriptRoot "train.py"

$ArgsList = @(
    $ScriptPath,
    "--base-model", $BaseModel,
    "--output-dir", $OutputDir,
    "--max-steps", $MaxSteps,
    "--micro-batch-size", $MicroBatchSize,
    "--grad-accum", $GradAccum,
    "--seq-len", $SeqLen,
    "--lora-r", $LoraR,
    "--lora-alpha", $LoraAlpha,
    "--lora-dropout", $LoraDropout,
    "--learning-rate", $LearningRate,
    "--smoke-samples", $SmokeSamples
)

if ($DatasetPath -ne "") {
    $ArgsList += "--dataset-path"
    $ArgsList += $DatasetPath
}

if ($CandidateId -ne "") {
    $ArgsList += "--candidate-id"
    $ArgsList += $CandidateId
}

if ($ResumeFromCheckpoint -ne "") {
    $ArgsList += "--resume-from-checkpoint"
    $ArgsList += $ResumeFromCheckpoint
}

if ($DryRun) {
    $ArgsList += "--dry-run"
}

Write-Host "[RUN] Executing: $PythonExe $($ArgsList -join ' ')" -ForegroundColor Yellow
Write-Host ""

& $PythonExe @ArgsList
$ExitCode = $LASTEXITCODE

if ($ExitCode -eq 0) {
    Write-Host ""
    Write-Host "[STATUS] QLoRA pipeline run completed successfully (Exit Code: $ExitCode)" -ForegroundColor Green
} else {
    Write-Host ""
    Write-Host "[STATUS] QLoRA pipeline execution failed (Exit Code: $ExitCode)" -ForegroundColor Red
}

exit $ExitCode
