param([Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Run,[int]$Mission=0,[string]$Lang='en-US',[ValidateRange(0.25,60)][double]$Step=2,[switch]$ManualLayout,[switch]$ReportsOnly,[switch]$EventsOnly)
$ErrorActionPreference='Stop'
$python=& "$PSScriptRoot\PythonPath.ps1"
if ($Mission -and (!$env:RECORDER_MISSIONS -or !(Test-Path -LiteralPath $env:RECORDER_MISSIONS -PathType Leaf))) {
    throw 'Set RECORDER_MISSIONS to a mission catalog JSON file before using -Mission.'
}
$dir=Join-Path $PSScriptRoot "Samples\$Run"
if (!(Test-Path "$dir\capture.json")){throw 'Stop recording before analysis.'}
function Invoke-RecorderStage([string]$scriptName,[string[]]$options) {
    & $python -X utf8 "$PSScriptRoot\$scriptName.py" $dir @options
    if ($LASTEXITCODE){throw "Stage $scriptName failed"}
}
if (!$ReportsOnly){
    if (!$ManualLayout){Invoke-RecorderStage calibrate @($Lang)}
    elseif (!(Test-Path "$dir\layout.json")){throw 'Manual mode needs layout.json, regions.json and icons.json'}
    Invoke-RecorderStage screen @('--lang',$Lang,'--step',$Step.ToString([Globalization.CultureInfo]::InvariantCulture))
    Invoke-RecorderStage tabs
}
Invoke-RecorderStage icons
Invoke-RecorderStage analyze
if ($EventsOnly){return}
Invoke-RecorderStage insights @("$Mission")
