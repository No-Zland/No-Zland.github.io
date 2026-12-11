# Read-only detection helper for the classroom demo.
# Run on the student PC (elevated recommended) and compare with the blog's
# "检测与处置清单". It does not stop or delete anything.

$ErrorActionPreference = "Continue"

Write-Host "=== Scheduled task ==="
Get-ScheduledTask -TaskName "ClassroomStudentAgent" -ErrorAction SilentlyContinue |
    Format-List TaskName, State, Principal, Actions, Triggers
Get-ScheduledTaskInfo -TaskName "ClassroomStudentAgent" -ErrorAction SilentlyContinue |
    Format-List LastRunTime, LastTaskResult, NextRunTime, NumberOfMissedRuns

Write-Host "=== Process / command line ==="
Get-CimInstance Win32_Process |
    Where-Object { $_.CommandLine -match "student.py|ClassroomStudent" } |
    Select-Object ProcessId, ParentProcessId, Name, ExecutablePath, CommandLine |
    Format-List

Write-Host "=== TCP connections to teacher port 10062 ==="
Get-NetTCPConnection -RemotePort 10062 -ErrorAction SilentlyContinue |
    Select-Object LocalAddress, LocalPort, RemoteAddress, RemotePort, State, OwningProcess |
    Format-Table -AutoSize

Write-Host "=== Install directory ==="
$dir = "$env:ProgramData\ClassroomAgent"
if (Test-Path $dir) {
    Get-ChildItem $dir -Recurse -File |
        Select-Object FullName, Length, LastWriteTime |
        Format-Table -AutoSize
} else {
    Write-Host "not found: $dir"
}

Write-Host "=== Default route (network-cut check) ==="
Get-NetRoute -DestinationPrefix "0.0.0.0/0" -ErrorAction SilentlyContinue |
    Select-Object ifIndex, NextHop, RouteMetric |
    Format-Table -AutoSize

Write-Host ""
Write-Host "To remove the demo, use uninstall_student.ps1 and restore_network.ps1."
