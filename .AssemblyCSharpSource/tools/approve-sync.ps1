param(
    [string]$GameDir = ''
)

# Keeps Data/approvedassemblies.xml in sync with the local mod DLLs after a build.
# Only refreshes entries that are already approved (never adds new ones), so the
# native trust prompt only appears for DLLs the user has not accepted yet.
# The game reads the file at startup; while the game runs the write is skipped
# silently and the build continues.

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($GameDir)) {
    $dir = $PSScriptRoot
    while ($dir) {
        if ((Test-Path (Join-Path $dir 'Barotrauma.dll')) -and (Test-Path (Join-Path $dir 'LocalMods'))) {
            $GameDir = $dir
            break
        }
        $parent = Split-Path $dir -Parent
        if ($parent -eq $dir) { break }
        $dir = $parent
    }
}

if ([string]::IsNullOrWhiteSpace($GameDir)) {
    Write-Output 'approve-sync: game directory not found, skipped.'
    exit 0
}

$path = Join-Path $GameDir 'Data\approvedassemblies.xml'
if (-not (Test-Path $path)) {
    Write-Output 'approve-sync: approvedassemblies.xml not found, skipped.'
    exit 0
}

if (Get-Process -Name 'Barotrauma', 'DedicatedServer' -ErrorAction SilentlyContinue | Where-Object { $_.Threads.Count -gt 0 }) {
    Write-Output 'approve-sync: game is running, skipped (restart reloads the list).'
    exit 0
}

$doc = New-Object System.Xml.XmlDocument
$doc.PreserveWhitespace = $true
$doc.Load($path)

$localRoot = [System.IO.Path]::GetFullPath((Join-Path $GameDir 'LocalMods'))
$updated = 0
$unchanged = 0
$missing = 0

foreach ($entry in $doc.DocumentElement.ChildNodes) {
    if ($entry.NodeType -ne [System.Xml.XmlNodeType]::Element) { continue }
    $filePath = $entry.GetAttribute('filePath')
    if ([string]::IsNullOrWhiteSpace($filePath)) { continue }
    $native = $filePath.Replace('/', '\')
    if (-not $native.StartsWith($localRoot, [System.StringComparison]::OrdinalIgnoreCase)) { continue }

    if (-not (Test-Path -LiteralPath $native)) {
        $missing++
        continue
    }

    $md5 = (Get-FileHash -LiteralPath $native -Algorithm MD5).Hash
    if ($entry.GetAttribute('hash') -eq $md5) {
        $unchanged++
        continue
    }
    $entry.SetAttribute('hash', $md5)
    $updated++
}

if ($updated -gt 0) {
    $doc.Save($path)
}
Write-Output ('approve-sync: updated=' + $updated + ' unchanged=' + $unchanged + ' missing=' + $missing)
