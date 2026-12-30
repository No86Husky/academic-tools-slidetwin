# Golden-sample benchmark

## 0.6.0 offline regression checks

The public example in `docs/demo` includes an existing PowerPoint export. The automated tests replay that export, run the structural inventory, and compare expanded and compact text-layer plans. They do not build a fresh PowerPoint file. Run `python -m unittest discover -s tests -v` with the repository dependencies installed.

The public slide has 358 objects, of which 101 contain text. The projected text layer preserves 693 characters, geometry and the tested font fields. The original six highest-error tiles were concentrated in two parts of the slide. Spatial selection now limits duplicate crops and chooses up to six distinct areas. All thresholded tiles remain available in the full JSON report. The six previews alone cannot certify that every detail is correct.

The standalone Node test checks compact responses. Report sizes depend on paths and sample content. The cost of reading an entire report later, model reasoning, image processing and correction passes must be measured separately. Run `tests/test_windows_integration.ps1` in an interactive desktop session for the native smoke test before accepting a desktop release.

## Historical sample

This benchmark records the first end-to-end reconstruction without publishing the private reference slide, source deck, or extracted artwork.

The recorded golden sample validates the native PowerPoint rendering, comparison, protected-picture, and iterative correction layers introduced before v0.3. The v0.3+ image-only bootstrap and v0.4 MCP orchestration are validated structurally and must complete their Windows golden-sample run before the full image-only path is described as fully automatic.

## Environment

- 64-bit Windows desktop environment
- Desktop PowerPoint with COM automation
- PowerShell bridge with UTF-8 plan transport
- One 16:9 slide rendered by desktop PowerPoint at 1600 × 900
- Four specified artwork elements required to remain picture objects

## Results

| Stage | Pixel similarity | Global SSIM | Edge similarity | Composite score |
|---|---:|---:|---:|---:|
| Initial editable conversion | 0.9449 | 0.4267 | 0.9737 | 0.7175 |
| Global font-scale correction | 0.9560 | 0.4950 | 0.9777 | 0.7529 |
| Targeted text geometry and color correction | 0.9666 | 0.6790 | 0.9824 | 0.8404 |
| Editable rounded panels and shadows | 0.9708 | 0.7670 | 0.9829 | 0.8815 |

The final pixel similarity exceeded the requested 90% visual-fidelity threshold. The stricter composite score remained below 0.90 because it also penalizes glyph outlines and native font antialiasing differences.

## Integrity checks

- Source presentation hash recorded before every modification pass.
- All edits written to copied presentations.
- Four protected picture objects retained their identity, type, bounds, rotation, and crop geometry.
- No protected address was accepted by a modifying operation.
- Chinese text rendered without garbling.
- Font sweep tested multiple candidate CJK families; the original system sans-serif rendering remained the best whole-slide result.

## Interpretation

Pixel similarity, structural editability, and protected-object integrity are separate acceptance dimensions. A deck should not be flattened merely to raise SSIM. When exact font rasterization is unavailable, report the metric plateau and keep editable text.
