# All output belongs to a single run. Never change application-wide COM state.
function New-SlideTwinDirectory {
    param([string]$PathValue, [switch]$PrepareInPython)
    $root = [System.IO.Path]::GetFullPath($PathValue)
    [void][IO.Directory]::CreateDirectory($root)
    if ([IO.Directory]::GetFileSystemEntries($root).Length -gt 0) {
        $root = Join-Path $root ("run-" + [guid]::NewGuid().ToString("N").Substring(0, 12))
        [void][IO.Directory]::CreateDirectory($root)
    }
    if (-not $PrepareInPython) {
        # Competing runs cannot both claim an empty folder.
        $claim = [IO.File]::Open((Join-Path $root ".slidetwin-run"), [IO.FileMode]::CreateNew)
        $claim.Dispose()
    }
    return $root
}

function Copy-SlideTwinDeck {
    param([string]$Source, [string]$Directory)
    if ([IO.Path]::GetExtension($Source) -ine ".pptx") { throw "Expected a .pptx file" }
    $copy = Join-Path $Directory ("st-" + [guid]::NewGuid().ToString("N") + ".pptx")
    [IO.File]::Copy($Source, $copy, $false)
    return $copy
}

function Assert-SlideTwinDocument {
    param($Document, [string]$ExpectedPath)
    if ($null -eq $Document -or $null -eq $Document.Windows -or $null -eq $Document.Windows.Count -or $Document.Windows.Count -ne 0) {
        throw "Refusing to operate on a presentation with a user window."
    }
    if ($ExpectedPath -and [string]$Document.FullName -ine $ExpectedPath) {
        throw "PowerPoint returned an unexpected presentation."
    }
}

function Close-SlideTwinDocument {
    param($Document, [string]$ExpectedPath)
    if ($null -eq $Document) { return }
    # Callers pass only the result of Add(0) or Open on a private copy.
    Assert-SlideTwinDocument $Document $ExpectedPath
    $Document.Close()
}
