$configFile = Join-Path $PSScriptRoot 'recorder.local.json'
$settings = if (Test-Path -LiteralPath $configFile) {
    Get-Content -LiteralPath $configFile -Raw -Encoding utf8 | ConvertFrom-Json -AsHashtable
} else { @{} }

function Get-RecorderOption([string]$Name) {
    $value = [Environment]::GetEnvironmentVariable($Name)
    if ($null -ne $value) { return $value }
    return $settings[$Name]
}
