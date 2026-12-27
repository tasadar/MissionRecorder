$configFile = Join-Path $PSScriptRoot 'recorder.local.json'
$settings = @{}
if (Test-Path -LiteralPath $configFile) {
    # Windows PowerShell 5.1 returns a PSCustomObject from ConvertFrom-Json.
    $config = Get-Content -LiteralPath $configFile -Raw -Encoding utf8 | ConvertFrom-Json
    foreach ($property in $config.PSObject.Properties) {
        $settings[$property.Name] = $property.Value
    }
}

function Get-RecorderOption([string]$Name) {
    $value = [Environment]::GetEnvironmentVariable($Name)
    if ($null -ne $value) { return $value }
    return $settings[$Name]
}
