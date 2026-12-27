param([Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Run,[ValidateRange(0,2147483647)][int]$Mission=0,[switch]$ChooseMission,[switch]$AutoMatch,[switch]$Rematch,[string]$Lang='en-US',[ValidateRange(0.25,60)][double]$Step=2,[switch]$ManualLayout,[switch]$ReportsOnly,[switch]$EventsOnly)
$ErrorActionPreference='Stop'
$python=& "$PSScriptRoot\PythonPath.ps1"
if (([int]($Mission -gt 0) + [int]$ChooseMission.IsPresent + [int]$AutoMatch.IsPresent) -gt 1) {
    throw 'Choose one of -Mission, -ChooseMission or -AutoMatch.'
}
if ($EventsOnly -and ($Mission -or $ChooseMission -or $AutoMatch -or $Rematch)) {
    throw 'Mission selection requires the report stage.'
}
$dir=Join-Path $PSScriptRoot "Samples\$Run"
if (!(Test-Path "$dir\capture.json")){throw 'Stop recording before analysis.'}
function Invoke-RecorderStage([string]$scriptName,[string[]]$options) {
    & $python -X utf8 "$PSScriptRoot\$scriptName.py" $dir @options
    if ($LASTEXITCODE){throw "Stage $scriptName failed"}
}
function Update-MissionReport {
    $options=@('--report','--run',$Run)
    if ($Mission) { $options+=@('--mission',"$Mission") }
    if ($ChooseMission) { $options+='--choose' }
    if ($AutoMatch) { $options+='--auto' }
    & $python -B -X utf8 "$PSScriptRoot\postprocess.py" @options
    if ($LASTEXITCODE) { throw 'Mission report failed.' }
}
if ($Rematch) { Update-MissionReport; return }
if (!$ReportsOnly){
    if (!$ManualLayout){Invoke-RecorderStage calibrate @($Lang)}
    elseif (!(Test-Path "$dir\layout.json")){throw 'Manual mode needs layout.json, regions.json and icons.json'}
    Invoke-RecorderStage screen @('--lang',$Lang,'--step',$Step.ToString([Globalization.CultureInfo]::InvariantCulture))
    Invoke-RecorderStage tabs
}
Invoke-RecorderStage icons
Invoke-RecorderStage analyze
if ($EventsOnly){return}
Update-MissionReport
