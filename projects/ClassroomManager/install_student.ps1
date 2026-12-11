# Installs the classroom student agent as a "at logon" scheduled task.
# Run this in an elevated PowerShell on each school-owned student PC.
#
# "At logon" (not a session-0 service) is intentional: screen capture and
# input injection must happen inside the logged-on interactive session.
#
# Example:
#   .\install_student.ps1 -Server 192.168.1.10 -Token "CHANGE-ME" -StartNow
#   .\install_student.ps1 -Server 192.168.1.10 -Token "..." -TaskUser "LAB\Student"

param(
    [Parameter(Mandatory = $true)][string]$Server,
    [int]$Port = 10062,
    [Parameter(Mandatory = $true)][string]$Token,
    [string]$Name = "",
    [string]$TaskUser = "$env:USERDOMAIN\$env:USERNAME",
    [string]$InstallDir = "$env:ProgramData\ClassroomAgent",
    [switch]$StartNow
)

$ErrorActionPreference = "Stop"

function Test-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-Admin)) {
    throw "请以管理员身份运行此脚本。"
}
if ($Token -eq "CHANGE-ME" -or $Token.Length -lt 8) {
    Write-Warning "令牌过短或仍是示例值，建议至少 12 个随机字符。"
}
if ($Server -eq "127.0.0.1" -and $TaskUser -notmatch "SYSTEM") {
    Write-Warning "服务端是 127.0.0.1：学生端会连接自己，仅适合本机演示。"
}
if ($TaskUser -eq "$env:USERDOMAIN\$env:USERNAME") {
    Write-Warning "任务将绑定当前账号 $TaskUser。机房批量部署请用 -TaskUser 'LAB\Student' 指向学生登录账号。"
}

$AppDir = Join-Path $InstallDir "app"
New-Item -ItemType Directory -Force -Path $AppDir | Out-Null

# --- copy source files ------------------------------------------------------ #
foreach ($file in @("student.py", "protocol.py", "winops.py")) {
    $source = Join-Path $PSScriptRoot $file
    if (-not (Test-Path $source)) {
        throw "缺少文件：$source"
    }
    Copy-Item $source (Join-Path $AppDir $file) -Force
}

# --- choose executable ------------------------------------------------------ #
$packaged = Join-Path $PSScriptRoot "ClassroomStudent.exe"
if (-not (Test-Path $packaged)) {
    $candidate = Join-Path $PSScriptRoot "dist\ClassroomStudent.exe"
    if (Test-Path $candidate) { $packaged = $candidate }
}
if (Test-Path $packaged) {
    Copy-Item $packaged (Join-Path $AppDir "ClassroomStudent.exe") -Force
    $exe = Join-Path $AppDir "ClassroomStudent.exe"
    $arguments = "--config `"$InstallDir\config.json`""
} else {
    $pythonw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
    if (-not $pythonw) {
        $pythonw = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
    }
    if (-not $pythonw) {
        throw "未找到 Python。请先安装 Python，或把 ClassroomStudent.exe 放在本脚本同目录。"
    }
    $exe = $pythonw
    $arguments = "`"$AppDir\student.py`" --config `"$InstallDir\config.json`""
}

# --- config ----------------------------------------------------------------- #
$config = [ordered]@{
    server        = $Server
    port          = $Port
    token         = $Token
    name          = $Name
    simulate      = $false
    allow_input   = $true
    allow_power   = $true
    allow_network = $true
    view_fps      = 15
    view_quality  = 75
    view_width    = 1280
}
$configPath = Join-Path $InstallDir "config.json"
$config | ConvertTo-Json -Depth 4 | Set-Content -Path $configPath -Encoding UTF8

# --- scheduled task --------------------------------------------------------- #
$taskName = "ClassroomStudentAgent"
$action = New-ScheduledTaskAction -Execute $exe -Argument $arguments -WorkingDirectory $AppDir
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $TaskUser
$principal = New-ScheduledTaskPrincipal -UserId $TaskUser -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Days 3650)

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Force | Out-Null

Write-Host ""
Write-Host "已安装：$taskName"
Write-Host "  程序：$exe $arguments"
Write-Host "  配置：$configPath"
Write-Host "  触发：用户 $TaskUser 登录时（最高权限、隐藏窗口）"
Write-Host "  说明：学生端无界面，但任务计划程序和管理员仍可见；不做进程隐藏。"
Write-Host ""

if ($StartNow) {
    Start-ScheduledTask -TaskName $taskName
    Write-Host "已立即启动学生端。"
}

Write-Host "卸载：.\uninstall_student.ps1"
