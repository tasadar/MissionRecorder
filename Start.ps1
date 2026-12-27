param([ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Run,[ValidateSet('en-US','ru')][string]$Lang='en-US',[ValidateSet('TQ','Eden')][string]$Client)
$ErrorActionPreference='Stop'
[void][IO.Directory]::CreateDirectory("$PSScriptRoot\Samples")
if (!$Client) {
    $Client = if ($Run -like 'Local-*' -or (!$Run -and !$env:RECORDER_TQ -and $env:RECORDER_EDEN)) {'Eden'} else {'TQ'}
}
$variable = 'RECORDER_' + $Client.ToUpperInvariant()
$path = [Environment]::GetEnvironmentVariable($variable)
if (!$path -or !(Test-Path -LiteralPath $path -PathType Leaf) -or (Split-Path -Leaf $path) -ne 'exefile.exe') {
    throw "Set $variable to the path of exefile.exe before recording."
}
[Environment]::SetEnvironmentVariable($variable, (Get-Item -LiteralPath $path).FullName)
if ($env:RECORDER_EDEN -and $env:RECORDER_TQ -and $env:RECORDER_EDEN -eq $env:RECORDER_TQ) {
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
Start-Process -FilePath $python -WorkingDirectory $PSScriptRoot -ArgumentList @('record.py',"Samples\$Run",('"'+[Environment]::GetFolderPath('MyDocuments')+'"'),$Lang,$prefix) -WindowStyle Normal -PassThru
