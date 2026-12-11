param(
    [string]$Icon = "",
    [string]$Name = "RSMClient"
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "Installing build dependencies..."
python -m pip install -r requirements-dev.txt

$arguments = @(
    "-F",
    "-w",
    "--clean",
    "--noconfirm",
    "--name", $Name,
    "client.py"
)
if ($Icon) {
    $arguments = @("-i", $Icon) + $arguments
}

Write-Host "Building $Name.exe ..."
python -m PyInstaller @arguments

Write-Host ""
Write-Host "Done: dist\$Name.exe"
Write-Host "Copy config.example.json next to the exe as config.json to skip the dialog."
