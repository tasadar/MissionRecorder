[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Run,
    [ValidateSet('en-US','ru')][string]$Lang,
    [switch]$ManualLayout,
    [switch]$ReportsOnly,
    [switch]$IndexOnly
)
$ErrorActionPreference='Stop'
if (([int]$ManualLayout.IsPresent+[int]$ReportsOnly.IsPresent+[int]$IndexOnly.IsPresent) -gt 1) {throw 'Choose one mode'}
$python=& "$PSScriptRoot\PythonPath.ps1"
$options=@('--run',$Run)
if($Lang){$options+=@('--lang',$Lang)}
if($ManualLayout){$options+='--manual-layout'}
if($ReportsOnly){$options+='--reports-only'}
if($IndexOnly){$options+='--index-only'}
& $python -B -X utf8 "$PSScriptRoot\postprocess.py" @options
if($LASTEXITCODE){throw 'Could not queue analysis'}
"$PSScriptRoot\Samples\$Run\analysis.json"
