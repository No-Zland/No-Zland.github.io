# Restores IPv4 default routes saved by the classroom agent.
# The agent normally restores automatically; use this after a crash.
#
#   .\restore_network.ps1
#   .\restore_network.ps1 -StatePath "C:\Users\Student\AppData\Local\ClassroomAgent\net_state.json"

param(
    [string]$StatePath = ""
)

$ErrorActionPreference = "Stop"

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "请以管理员身份运行此脚本。"
}

$files = @()
if ($StatePath) {
    if (Test-Path $StatePath) { $files = @(Get-Item $StatePath) }
} else {
    $files = @(Get-ChildItem "$env:SystemDrive\Users\*\AppData\Local\ClassroomAgent\net_state.json" -ErrorAction SilentlyContinue)
    $systemState = "$env:ProgramData\ClassroomAgent\net_state.json"
    if (Test-Path $systemState) { $files += Get-Item $systemState }
}

if (-not $files) {
    Write-Host "没有找到 net_state.json，无需恢复。"
    exit 0
}

foreach ($file in $files) {
    Write-Host "恢复：$($file.FullName)"
    $state = Get-Content -LiteralPath $file.FullName -Raw | ConvertFrom-Json
    foreach ($route in @($state.routes)) {
        $gateway = [string]$route.NextHop
        $ifIndex = [int]$route.ifIndex
        $metric = [int]$route.RouteMetric
        if (-not $gateway -or $gateway -eq "0.0.0.0" -or $ifIndex -le 0) {
            continue
        }
        try {
            New-NetRoute -DestinationPrefix "0.0.0.0/0" -NextHop $gateway `
                -InterfaceIndex $ifIndex -RouteMetric $metric -ErrorAction Stop | Out-Null
            Write-Host "  + 默认路由 $gateway if=$ifIndex metric=$metric"
        } catch {
            Write-Warning "  恢复失败：$($_.Exception.Message)"
        }
    }
    Remove-Item -LiteralPath $file.FullName -Force -ErrorAction SilentlyContinue
}
