param([switch]$Windowed)
$name = if ($Windowed) {'pythonw.exe'} else {'python.exe'}
if ($env:RECORDER_PYTHON) {
    $exe = Join-Path (Split-Path -Parent $env:RECORDER_PYTHON) $name
} elseif (Test-Path "$PSScriptRoot\.venv\Scripts\$name") {
    $exe = "$PSScriptRoot\.venv\Scripts\$name"
} else {
    $exe = (Get-Command $name -CommandType Application -ErrorAction Stop).Source
}
(Get-Item -LiteralPath $exe -ErrorAction Stop).FullName
