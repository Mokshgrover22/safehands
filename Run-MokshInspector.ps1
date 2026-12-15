$ErrorActionPreference = 'Stop'
$ProjectRoot = $PSScriptRoot
$InspectorRoot = Join-Path $ProjectRoot 'inspector-source'
$SafeHandsRoot = Join-Path $ProjectRoot 'safehands'
$CatalogPath = Join-Path $ProjectRoot 'safehands-mcp-inspector-catalog.json'

$nodeCommand = Get-Command node -ErrorAction SilentlyContinue
if (-not $nodeCommand) { throw 'Node.js is required. Install Node 22.23.4+, 24.22.1+, or 26.12.1+ and rerun this script.' }
$nodeVersion = (& $nodeCommand.Source --version).TrimStart('v')
$version = [version]$nodeVersion
$nodeSupported = (($version.Major -eq 22) -and ($version -ge [version]'22.23.4')) -or (($version.Major -eq 24) -and ($version -ge [version]'24.22.1')) -or ($version.Major -ge 26 -and $version -ge [version]'26.12.1')
if (-not $nodeSupported) { throw "MCP Inspector 2.19.0 needs Node 22.23.4+, 24.22.1+, or 26.12.1+. Found v$nodeVersion. Update Node.js, then rerun." }

$pythonCandidates = @(
    (Join-Path $SafeHandsRoot '.venv\Scripts\python.exe'),
    (Join-Path $SafeHandsRoot 'venv\Scripts\python.exe')
)
$pythonPath = $pythonCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $pythonPath) {
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($pythonCommand) { $pythonPath = $pythonCommand.Source }
}
if (-not $pythonPath) { throw 'Python was not found. Create the SafeHands virtual environment using safehands\README.md.' }

if (-not (Test-Path -LiteralPath $CatalogPath)) {
    $catalog = @{
        mcpServers = @{
            safehands = @{
                type = 'stdio'
                command = $pythonPath
                args = @((Join-Path $SafeHandsRoot 'server.py'))
                cwd = $SafeHandsRoot
            }
        }
    }
    $catalog | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $CatalogPath -Encoding utf8
}

Push-Location $InspectorRoot
try {
    if (-not (Test-Path -LiteralPath (Join-Path $InspectorRoot 'node_modules'))) {
        Write-Host 'Installing MCP Inspector dependencies (first launch only)…'
        & npm.cmd install
        if ($LASTEXITCODE -ne 0) { throw 'Inspector dependency installation failed.' }
    }
    if (-not (Test-Path -LiteralPath (Join-Path $InspectorRoot 'clients\launcher\build\index.js'))) {
        Write-Host 'Building MCP Inspector…'
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw 'Inspector build failed.' }
    }
    $env:MCP_CATALOG_PATH = $CatalogPath
    Write-Host 'Starting Moksh’s MCPserver in MCP Inspector 2.19.0…'
    & npm.cmd run web
    if ($LASTEXITCODE -ne 0) { throw 'MCP Inspector exited with an error.' }
}
finally {
    Remove-Item Env:\MCP_CATALOG_PATH -ErrorAction SilentlyContinue
    Pop-Location
}
