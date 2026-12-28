param([switch]$Windowed)
$name = if ($Windowed) {'pythonw.exe'} else {'python.exe'}
. "$PSScriptRoot\Settings.ps1"
# The recorder can be started by an absolute path to a portable PowerShell.
if (!(Get-RecorderOption RECORDER_PWSH) -and (Test-Path "$PSHOME\pwsh.exe")) {
    $env:RECORDER_PWSH = "$PSHOME\pwsh.exe"
}
$pythonPath = Get-RecorderOption RECORDER_PYTHON
if ($pythonPath) {
    $exe = Join-Path (Split-Path -Parent $pythonPath) $name
} elseif (Test-Path "$PSScriptRoot\.venv\Scripts\$name") {
    $exe = "$PSScriptRoot\.venv\Scripts\$name"
} else {
    $exe = (Get-Command $name -CommandType Application -ErrorAction Stop).Source
}
(Get-Item -LiteralPath $exe -ErrorAction Stop).FullName
