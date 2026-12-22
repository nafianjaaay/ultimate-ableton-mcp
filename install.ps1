# One-click Windows installer for Ultimate Ableton MCP
param(
    [ValidateSet("default", "full")]
    [string]$Profile = "full",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Ultimate Ableton MCP installer (profile: $Profile)" -ForegroundColor Cyan

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv..." -ForegroundColor Yellow
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

if (-not $DryRun) {
    Push-Location $RepoRoot
    try {
        uv sync --python 3.12
        uv run ultimate-ableton-mcp install
        uv run ultimate-ableton-mcp doctor --json
    } finally {
        Pop-Location
    }
} else {
    Write-Host "[DryRun] Would run: uv sync --python 3.12 && uv run ultimate-ableton-mcp install"
}

# Print ready-to-paste Claude Desktop / Cursor MCP config
$CfgJson = @{
    mcpServers = @{
        UltimateAbletonMCP = @{
            command = "uv"
            args = @("--directory", $RepoRoot, "run", "ultimate-ableton-mcp", "serve", "--profile", $Profile)
        }
    }
} | ConvertTo-Json -Depth 5

Write-Host "`nAdd this to your MCP client config:" -ForegroundColor Green
Write-Host $CfgJson
Write-Host "`nThen restart Ableton Live 12 -> Settings > Link, Tempo & MIDI -> Control Surface: UltimateAbletonMCP." -ForegroundColor Yellow
