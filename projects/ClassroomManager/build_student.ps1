# Builds a single-file, windowless student agent.
# Run from this directory:  .\build_student.ps1

param(
    [string]$Name = "ClassroomStudent",
    [string]$Icon = ""
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "Installing build dependency (PyInstaller)..."
python -m pip install "pyinstaller>=6.0"

$arguments = @(
    "-F",
    "-w",
    "--clean",
    "--noconfirm",
    "--name", $Name,
    "student.py"
)
if ($Icon) {
    $arguments = @("-i", $Icon) + $arguments
}

python -m PyInstaller @arguments

Write-Host ""
Write-Host "Done: dist\$Name.exe"
Write-Host "Next: copy the exe next to install_student.ps1, then run the installer."
