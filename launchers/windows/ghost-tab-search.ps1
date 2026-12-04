<#
.SYNOPSIS
Ghost-Tab OS — Windows Quick-Search Script (PowerShell / Windows Terminal / Flow Launcher / PowerToys Run)
.EXAMPLE
.\ghost-tab-search.ps1 "obsidian"
#>
param(
    [Parameter(Position=0, ValueFromRemainingArguments=$true)]
    [string[]]$Query,
    [switch]$OpenFirst
)

$q = ($Query -join " ").Trim()
if (-not $q) {
    Start-Process "http://127.0.0.1:4884"
    exit 0
}

$encoded = [uri]::EscapeDataString($q)
try {
    $resp = Invoke-RestMethod -Uri "http://127.0.0.1:4884/api/search?q=$encoded&limit=15" -TimeoutSec 3
    Write-Host "Treffer: $($resp.count) in $($resp.elapsed_ms) ms" -ForegroundColor Green
    $i = 0
    foreach ($it in $resp.items) {
        $i++
        $badge = if ($it.kind -eq "ghost_tab") { "[GHOST]" } else { "[BM]" }
        Write-Host ("{0,2}. {1} {2}  |  {3}" -f $i, $badge, $it.title, $it.domain)
    }
    if ($OpenFirst -and $resp.items.Count -gt 0) {
        Start-Process $resp.items[0].url
    }
} catch {
    Write-Host "Ghost-Tab Companion (http://127.0.0.1:4884) läuft nicht. Bitte zuerst starten." -ForegroundColor Yellow
}
