# Install a fresh copy of the extracted PIR release.
[CmdletBinding()]
param(
    [string]$Destination = 'C:\PIR'
)

$ErrorActionPreference = 'Stop'
$source = [IO.Path]::GetFullPath($PSScriptRoot).TrimEnd('\')
if (Test-Path -LiteralPath (Join-Path $source 'PIR\Start.cmd') -PathType Leaf) {
    $source = Join-Path $source 'PIR'
}
$target = [IO.Path]::GetFullPath($Destination).TrimEnd('\')
$comparison = [StringComparison]::OrdinalIgnoreCase

if ($source -eq $target) {
    Write-Output "PIR is already in $target. Open Start.cmd to get started."
    return
}
if (
    $target.StartsWith($source + '\', $comparison) -or
    $source.StartsWith($target + '\', $comparison)
) {
    throw 'Choose a destination outside the extracted release.'
}
if (Test-Path -LiteralPath $target) {
    throw "Destination already exists: $target. Back up its data before upgrading."
}
foreach ($file in 'Start.cmd', 'Run.cmd', 'app.py', 'web\index.html') {
    if (!(Test-Path -LiteralPath (Join-Path $source $file) -PathType Leaf)) {
        throw "Extract the complete PIR release first. Missing $file."
    }
}

New-Item -ItemType Directory -Path $target | Out-Null

$copyArgs = @(
    $source, $target, '/E', '/XJ', '/R:1', '/W:2', '/COPY:DAT'
    '/XD', '.git', 'data', 'models', 'runtime', 'temp', '__pycache__', 'backup-*', 'setup-*', 'modernize'
    '/XF', '*.pyc', '*.pyo', '*.sqlite*', '*.db', 'PIR-*.json'
)
& robocopy.exe @copyArgs
if ($LASTEXITCODE -ge 8) {
    throw "Installation copy failed (Robocopy exit code $LASTEXITCODE). Check $target before retrying."
}

Write-Output "PIR installed in $target. Open Start.cmd to get started."
