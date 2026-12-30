# Offline test. Never create COM objects in this script.
$ErrorActionPreference = "Stop"
$scripts = Join-Path $PSScriptRoot "../plugins/ppt-visual-reconstructor/scripts"
. (Join-Path $scripts "safe_output.ps1")
foreach ($source in Get-ChildItem -LiteralPath $scripts -Filter "*.ps1") {
    $errorsFound = $null
    $tokens = $null
    $null = [Management.Automation.Language.Parser]::ParseFile($source.FullName, [ref]$tokens, [ref]$errorsFound)
    if ($errorsFound.Count) { throw "$source $errorsFound" }
    $code = [IO.File]::ReadAllText($source.FullName)
    if ($code -match '\.Quit\s*\(|DisplayAlerts\s*=|ActivePresentation|\.Saved\s*=|Stop-Process|taskkill|\.Presentations\.Add\(\s*\)') {
        throw "Shared PowerPoint state mutation in $source"
    }
    if ($source.Name -ne "safe_output.ps1" -and $code -match '\.Close\s*\(') {
        throw "Use the guarded close helper in $source"
    }
}

function New-TestDocument([int]$Windows, [string]$Path) {
    $doc = [pscustomobject]@{ Windows = [pscustomobject]@{ Count = $Windows }; FullName = $Path; Closed = $false }
    $doc | Add-Member -MemberType ScriptMethod -Name Close -Value { $this.Closed = $true }
    return $doc
}
$userDoc = New-TestDocument 1 "edit.pptx"
$wrongDoc = New-TestDocument 0 "another.pptx"
$jobDoc = New-TestDocument 0 "job.pptx"
foreach ($doc in @($userDoc, $wrongDoc)) {
    $blocked = $false
    try { Close-SlideTwinDocument $doc "job.pptx" } catch { $blocked = $true }
    if (!$blocked -or $doc.Closed) { throw "Unexpected close" }
}
$blocked = $false
try { Close-SlideTwinDocument $userDoc } catch { $blocked = $true }
if (!$blocked -or $userDoc.Closed) { throw "User window closed" }
Close-SlideTwinDocument $jobDoc "job.pptx"
if (!$jobDoc.Closed) { throw "Owned hidden document left open" }

$root = Join-Path ([IO.Path]::GetTempPath()) ("slidetwin-test-" + [guid]::NewGuid().ToString("N"))
$first = New-SlideTwinDirectory $root
$original = Join-Path $first "reconstructed.pptx"
[IO.File]::WriteAllText($original, "sentinel")
$second = New-SlideTwinDirectory $root
$duplicate = Copy-SlideTwinDeck $original $second
[IO.File]::WriteAllText($duplicate, "changed")
if ($first -eq $second -or [IO.File]::ReadAllText($original) -ne "sentinel") { throw "Run collision" }
[IO.File]::Delete($duplicate)
[IO.File]::Delete($original)
foreach ($dir in @($second, $first)) {
    [IO.File]::Delete((Join-Path $dir ".slidetwin-run"))
    [IO.Directory]::Delete($dir)
}
Write-Host "PowerShell syntax, session isolation and output isolation passed."
