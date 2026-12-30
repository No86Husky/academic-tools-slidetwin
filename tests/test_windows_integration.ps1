# Opt-in test for an interactive desktop with PowerPoint. No user decks as input.
$ErrorActionPreference = "Stop"
if (Get-Process -Name POWERPNT -ErrorAction SilentlyContinue) {
    throw "Run this test only in an idle PowerPoint session."
}
$scripts = (Resolve-Path (Join-Path $PSScriptRoot "../plugins/ppt-visual-reconstructor/scripts")).Path
$root = Join-Path ([IO.Path]::GetTempPath()) ("st-check-" + [guid]::NewGuid().ToString("N"))
[void][IO.Directory]::CreateDirectory($root)
$plan = (Resolve-Path (Join-Path $PSScriptRoot "../examples/compact-scene.json")).Path
Write-Host "Isolated run directory: $root"

function Invoke-Stage {
    param([string]$Name, [string]$Folder, [string[]]$StageArgs)
    $out = Join-Path $root $Folder
    $scriptPath = Join-Path $scripts $Name
    & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $scriptPath -OutputDirectory $out @StageArgs | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Failed stage: $Folder" }
}

Invoke-Stage "probe_powerpoint_v4.ps1" "probe" @()
$reference = Join-Path $root "probe/powerpoint-probe.png"
# The probe PNG supplies only the canvas dimensions for this object-level test.
Invoke-Stage "build_powerpoint_from_scene_v1.ps1" "build" @("-ReferenceImagePath", $reference, "-ScenePlanPath", $plan)
$deck = Join-Path $root "build/reconstructed-from-image.pptx"
$build = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $root "build/image-only-build-result.json") | ConvertFrom-Json
if ($build.text_verified_count -ne 3 -or $build.group_count -ne 2) { throw "Unexpected native objects" }
$hash = (Get-FileHash -LiteralPath $deck).Hash
Invoke-Stage "inspect_powerpoint_v1.ps1" "inspect" @("-PresentationPath", $deck)
$inspect = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $root "inspect/powerpoint-inspection.json") | ConvertFrom-Json
if ($inspect.slides[0].top_level_object_count -ne 3) { throw "Expected title and two groups" }
$edit = Join-Path $root "edit.json"
'{"version":1,"protected_addresses":[],"operations":[{"op":"set_font_size","address":"1/1","font_size_pt":29}]}' | Set-Content -LiteralPath $edit -Encoding UTF8
Invoke-Stage "apply_powerpoint_plan_v4.ps1" "correct" @("-PresentationPath", $deck, "-PlanPath", $edit)
if ($hash -ne (Get-FileHash -LiteralPath $deck).Hash) { throw "Source deck changed" }
$copy = Join-Path $root "correct/reconstructed.pptx"
Invoke-Stage "inspect_powerpoint_v1.ps1" "verify" @("-PresentationPath", $copy)
$after = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $root "verify/powerpoint-inspection.json") | ConvertFrom-Json
if ($after.slides[0].objects[0].text_style.font_size_pt -ne 29) { throw "Target edit missing" }
Write-Host "Native build, grouping, inspection, correction and source safety passed."
