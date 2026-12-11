# Removes the classroom student agent scheduled task and restores routes.
# Run elevated.

param(
    [string]$TaskName = "ClassroomStudentAgent",
    [string]$InstallDir = "$env:ProgramData\ClassroomAgent",
    [switch]$RemoveFiles
)

$ErrorActionPreference = "Stop"

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "请以管理员身份运行此脚本。"
}

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($task) {
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "已删除计划任务：$TaskName"
} else {
    Write-Host "计划任务不存在：$TaskName"
}

# The agent restores the route on a clean exit. This covers a crash or a
# machine where the task was killed before it could clean up.
$restore = Join-Path $PSScriptRoot "restore_network.ps1"
if (Test-Path $restore) {
    & $restore
}

if ($RemoveFiles) {
    if (Test-Path $InstallDir) {
        Remove-Item -LiteralPath $InstallDir -Recurse -Force
        Write-Host "已删除安装目录：$InstallDir"
    }
} else {
    Write-Host "保留安装目录：$InstallDir（加 -RemoveFiles 可删除）"
}

Write-Host ""
Write-Host "注意：如果学生端仍在“最高权限”下被其他方式启动，需要手动结束进程。"
