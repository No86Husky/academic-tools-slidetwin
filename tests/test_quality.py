from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "ppt-visual-reconstructor" / "scripts"))
from prepare_image_scene import validate_and_resolve, render_svg
from scene_tools import expand_scene, reserve_directory
from compare_slide_images import compare, review_samples


class QualityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.image = Image.new("RGB", (1600, 900), "white")
        self.assets = self.root / "assets"
        self.assets.mkdir()

    def resolve(self, elements, **kwargs):
        return validate_and_resolve(
            {"schema_version": "1.0", "slide": {}, "elements": elements, **kwargs},
            self.root / "scene.json", self.root / "ref.png", self.image, self.assets)

    def test_chinese_and_case_collisions(self):
        names = ["地铁图标", "医院图标", "icon-地铁", "icon-医院", "Icon", "CON", "Ａ", "asset-0"]
        for i in range(len(names)):
            self.image.paste((i*20, 0, 0), (i*32, 0, (i+1)*32, 32))
        plan, warnings = self.resolve([{
            "id": name, "role": "icon", "box": [i*32, 0, 32, 32],
            "source": {"type": "reference_crop"}} for i, name in enumerate(names)])
        files = [Path(obj["source"]["asset_path"]) for obj in plan["elements"]]
        self.assertEqual(len({p.name.casefold() for p in files}), len(names))
        self.assertEqual(len(warnings), len(names))
        for i, file in enumerate(files):
            with Image.open(file) as img:
                self.assertEqual(img.getpixel((5, 5))[0], i * 20)
        self.assertEqual(len(list(self.assets.glob("*.png"))), len(names))

    def test_reuse_theme_preserve_semantic_text(self):
        theme = self.root / "templates"
        theme.mkdir()
        (theme / "mark.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"/>')
        (theme / "theme.json").write_text(json.dumps({
            "styles": {"body": {"font": {"size_pt": 16, "family": "Arial", "family_east_asian": "Microsoft YaHei"}}},
            "assets": {"mark": {"type": "file", "path": "mark.svg"}}}))
        text = "Δ −0.0383，95% CI"
        elements = [{"id": "t", "style": "body", "box": [10, 30, 400, 30],
                     "font": {"bold": True}, "text": text},
                    {"id": "icon", "asset": "mark", "box": [10, 70, 80, 80]}]
        scene, warnings = self.resolve(elements, theme_file="templates/theme.json")
        self.assertFalse(warnings)
        t, icon = scene["elements"]
        self.assertEqual(t["font"]["size_pt"], 16)
        self.assertTrue(t["font"]["bold"])
        self.assertEqual(t["text"], text)
        self.assertEqual(icon["classification"], "svg_object")
        self.assertTrue(Path(icon["source"]["asset_path"]).samefile(theme / "mark.svg"))
        render_svg(scene, self.root / "test.svg")
        self.assertIn(text, (self.root / "test.svg").read_text(encoding="utf-8"))
        self.assertEqual(self.resolve(scene["elements"])[0]["elements"], scene["elements"])

    def test_only_normalize_explicit_peers_and_small_offsets(self):
        elements = [{"id": f"t{i}", "role": "heading", "align_row": "titles",
                     "box": [i*300, 80+i, 260, 40], "text": "Heading",
                     "font": {"size_pt": size, "family": "X" if i >= 2 else "Y"},
                     "keep_style": i == 3} for i, size in enumerate([18.2, 18, 17.9, 24])]
        scene, warnings = self.resolve(elements, typography="normalize")
        self.assertFalse(warnings)
        self.assertEqual([a["font"]["size_pt"] for a in scene["elements"]], [18, 18, 18, 24])
        self.assertEqual([a["font"]["family"] for a in scene["elements"]], ["Y", "Y", "Y", "X"])
        self.assertEqual(len({a["bounds_px"][1] for a in scene["elements"]}), 1)
        scene, warnings = self.resolve(elements, typography="preserve")
        self.assertTrue(warnings)
        self.assertEqual(scene["elements"][2]["font"]["size_pt"], 17.9)
        elements[1]["font"]["size_pt"] = 30
        scene, warnings = self.resolve(elements, typography="normalize")
        self.assertTrue(any("size range" in w for w in warnings))
        self.assertEqual(scene["elements"][1]["font"]["size_pt"], 30)

    def test_invalid_and_overlap(self):
        with self.assertRaisesRegex(ValueError, "Unknown style"):
            self.resolve([{"style": "unknown"}])
        with self.assertRaisesRegex(ValueError, "Unknown asset"):
            self.resolve([{"asset": "missing"}])
        _, warnings = self.resolve([{"text": "A", "id": name, "box": [1, 1, 10, 10]} for name in "ab"])
        self.assertTrue(any("overlapping" in w for w in warnings))

    def test_long_heading_is_flagged_by_id_without_blind_enlargement(self):
        labels = [{"id": f"label{i}", "role": "subhead", "text": "Title",
                   "box": [60, 80+i*60, 160, 26], "font": {"size_pt": size}}
                  for i, size in enumerate([11.2, 11.2, 9.2])]
        scene, warnings = self.resolve(labels, typography="normalize")
        self.assertEqual(scene["elements"][-1]["font"]["size_pt"], 9.2)
        self.assertIn("Check label2 against 11.2 pt peers", warnings[0])

    def test_refuse_output_reuse(self):
        reserve_directory(self.root / "r")
        with self.assertRaises(FileExistsError):
            reserve_directory(self.root / "r")

    def test_reusable_svg_and_text_refs(self):
        (self.root / "verified.json").write_text(json.dumps({"value": "−0.0383"}))
        scene, warnings = self.resolve([
            {"id": "i1", "icon": "metro", "box": [1, 2, 60, 30], "group": "a"},
            {"id": "i2", "icon": "metro", "box": [75, 2, 30, 30], "group": "a"},
            {"id": "txt", "text_ref": "value", "box": [2, 72, 100, 30]},
        ], text_file="verified.json")
        self.assertFalse(warnings)
        first, second, text = scene["elements"]
        self.assertEqual(first["source"]["asset_path"], second["source"]["asset_path"])
        self.assertEqual(first["bounds_px"], [16, 2, 30, 30])
        self.assertEqual(first["classification"], "svg_object")
        self.assertEqual(text["text"], "−0.0383")
        self.assertTrue(Path(first["source"]["asset_path"]).read_text().startswith("<svg"))
        self.assertEqual(first["group"], "a")
        with self.assertRaisesRegex(ValueError, "Unknown built-in icon"):
            self.resolve([{"id": "i", "icon": "missing", "box": [1, 1, 20, 20]}])

    def test_no_interleaved_groups(self):
        scene, warnings = self.resolve([
            {"id": "one", "group": "c", "text": "One", "box": [5, 5, 20, 20]},
            {"id": "two", "text": "Two", "box": [5, 35, 20, 20]},
            {"id": "three", "group": "c", "text": "Three", "box": [5, 65, 20, 20]}])
        self.assertTrue(any("interleaved" in x for x in warnings))
        self.assertFalse(any("group" in x for x in scene["elements"]))

    def test_review_samples_prioritize_distinct_regions(self):
        boxes = [(64, 0), (128, 0), (256, 0), (192, 0), (0, 640), (960, 640), (512, 448)]
        issues = [{"box": [x, y, 64, 64]} for x, y in boxes]
        samples = review_samples(issues, 1024, 704, limit=4)
        self.assertEqual([s["box"][:2] for s in samples], [[64, 0], [0, 640], [960, 640], [512, 448]])
        self.assertEqual(samples[2]["crop"], [864, 544, 1024, 704])
        self.assertEqual(len(issues), 7)
        self.assertEqual(len(review_samples(issues[:2], 1024, 704)), 1)
        self.assertEqual(review_samples([], 16, 16), [])

    def test_powershell_safety(self):
        command = shutil.which("powershell.exe") or shutil.which("pwsh")
        if not command:
            self.skipTest("PowerShell unavailable")
        subprocess.run([command, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-File", str(ROOT / "tests/test_safety.ps1")], check=True)

    def test_detect_missing_icon_at_high_global_score(self):
        self.image.paste("#0E3467", (0, 0, 1600, 100))
        candidate = self.root / "candidate.png"
        self.image.save(candidate)
        ref = self.root / "ref.png"
        self.image.paste("black", (184, 240, 216, 272))
        self.image.save(ref)
        result = compare(ref, candidate, self.root / "diff", "contain")
        self.assertGreater(result["metrics"]["pixel_similarity"], .999)
        self.assertGreater(result["review_region_count"], 0)
        self.assertEqual(len(result["review_samples"]), 1)
        self.assertTrue(Path(result["outputs"]["review_pairs"]).is_file())
        exact = compare(ref, ref, self.root / "same", "contain")
        self.assertEqual(exact["review_region_count"], 0)

    def test_round_trip_and_compact_size(self):
        styles = {role: {"kind": "text", "editable": True, "classification": "native_text",
                         "font": {"family": "Microsoft YaHei", "size_pt": size, "bold": size > 16},
                         "paragraph": {"align": "left", "vertical_align": "middle", "margin_left_pt": 0}}
                  for role, size in [("title", 20), ("body", 16), ("note", 12)]}
        elements = [{"id": f"t{i}", "style": role, "text": "示例 — 0.0383",
                     "box": [10, i*40, 300, 36]} for i, role in enumerate(list(styles)*6)]
        plan = {"schema_version": "1.0", "slide": {}, "styles": styles, "elements": elements}
        full = expand_scene(plan, self.root / "scene.json", [])
        def length(obj):
            return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
        self.assertLess(length(plan), length(full) * .6)
        copied = copy.deepcopy(plan)
        self.assertEqual(self.resolve(elements, styles=styles), self.resolve(full["elements"]))
        self.assertEqual(plan, copied)
        print(f"18 text objects: {length(full)} to {length(plan)} chars (plans, not billed tokens)")


if __name__ == "__main__":
    unittest.main()
