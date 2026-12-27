param([ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Run,[ValidateSet('en-US','ru')][string]$Lang='en-US',[ValidateSet('TQ','Eden')][string]$Client,[ValidateSet('en','ru')][string]$UiLanguage)
$ErrorActionPreference='Stop'
[void][IO.Directory]::CreateDirectory("$PSScriptRoot\Samples")
. "$PSScriptRoot\Settings.ps1"
$edenExe=Get-RecorderOption RECORDER_EDEN
$tqExe=Get-RecorderOption RECORDER_TQ
if (!$Client -and !$Run -and $edenExe) {
    $games=@(Get-Process exefile -ErrorAction SilentlyContinue)
    if ($games.Count -eq 1 -and $games[0].Path -eq [IO.Path]::GetFullPath($edenExe)) { $Client='Eden' }
}
if (!$Client) {
    $Client = if ($Run -like 'Local-*' -or (!$Run -and !$tqExe -and $edenExe)) {'Eden'} else {'TQ'}
}
$variable = 'RECORDER_' + $Client.ToUpperInvariant()
$path = Get-RecorderOption $variable
if (!$path -or !(Test-Path -LiteralPath $path -PathType Leaf) -or (Split-Path -Leaf $path) -ne 'exefile.exe') {
    throw "Set $variable to the path of exefile.exe before recording."
}
if ($edenExe -and $tqExe -and $edenExe -eq $tqExe) {
    throw 'Choose different executables for the two clients.'
}
$prefix=if($Client -eq 'Eden'){'Local'}else{'TQ'}
if(!$Run){
    $i=1
    do {$Run='{0}-{1:D3}' -f $prefix,$i; $i++} while(Test-Path "$PSScriptRoot\Samples\$Run")
}
if($Run -match '^(Local|TQ)-' -and $Run -notlike "$prefix-*"){throw "Run $Run conflicts with $Client"}
if(Test-Path "$PSScriptRoot\Samples\$Run"){throw "Run already exists: $Run"}
$python=& "$PSScriptRoot\PythonPath.ps1" -Windowed
Start-Process -FilePath $python -WorkingDirectory $PSScriptRoot -ArgumentList @('record.py',"Samples\$Run",('"'+[Environment]::GetFolderPath('MyDocuments')+'"'),$Lang,$prefix,$(if ($UiLanguage) {$UiLanguage} else {'default'})) -WindowStyle Normal -PassThru
