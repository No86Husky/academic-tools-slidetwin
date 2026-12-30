"""Exercise a real slide without starting a desktop application or using private inputs."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "docs" / "demo"
sys.path.insert(0, str(ROOT / "plugins" / "ppt-visual-reconstructor" / "scripts"))

from compare_slide_images import compare
from inspect_pptx import inspect_pptx
from prepare_image_scene import validate_and_resolve


class PublicDemoRegression(unittest.TestCase):
    def test_existing_render_and_diverse_pairs(self):
        expected = json.loads((DEMO / "demo-report.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as folder:
            report = compare(DEMO / "reference.png", DEMO / "reconstructed.png", Path(folder), "contain")
            for key, value in expected["visual_metrics"].items():
                self.assertAlmostEqual(report["metrics"][key], value, delta=0.001)
            samples = report["review_samples"]
            self.assertEqual(len(samples), 6)
            width, height = report["canvas"]["width"], report["canvas"]["height"]
            def cells(items):
                return {((x+w//2)*3//width, (y+h//2)*3//height) for x,y,w,h in
                        (sample["box"] for sample in items)}
            self.assertGreater(len(cells(samples)), len(cells(report["review_regions"][:6])))
            with Image.open(report["outputs"]["review_pairs"]) as pairs:
                self.assertEqual(pairs.height, 162 * len(samples))

    def test_compact_text_layer_preserves_content_and_geometry(self):
        # Project the saved text and geometry only. This is not OCR or native rendering.
        data = inspect_pptx(DEMO / "editable-demo.pptx")
        records = data["slides"][0]["objects"]
        expected = json.loads((DEMO / "demo-report.json").read_text(encoding="utf-8"))["powerpoint_structure"]
        self.assertEqual(len(records), expected["objects"])
        with Image.open(DEMO / "reference.png") as ref, tempfile.TemporaryDirectory() as folder:
            scale = ref.width / data["slide_size"]["width_emu"]
            styles, plain, compact = {}, [], []
            for record in records:
                if not record["text"]:
                    continue
                bounds = [round(record["bounds_emu"][k]*scale, 2) for k in ("x","y","width","height")]
                size = record["font_sizes_hundredth_pt"][0]
                family = record["fonts"][0] if record["fonts"] else "Microsoft YaHei"
                key = f"{family}-{size}"
                styles[key] = {"font": {"family": family, "size_pt": size/100}}
                label = {"text": record["text"], "id": f"t{len(plain)}"}
                plain.append({**label, **styles[key], "kind":"text", "bounds_px":bounds})
                compact.append({**label, "style":key, "box":bounds})
            def resolve(elements, presets):
                plan = {"schema_version":"1.0", "slide":{}, "styles":presets, "elements":elements}
                return validate_and_resolve(plan, Path(folder)/"test.json", DEMO/"reference.png",
                                            ref, Path(folder))[0]["elements"]
            old, new = resolve(plain, {}), resolve(compact, styles)
            self.assertEqual(len(old), expected["text_objects"])
            self.assertEqual(sum(len(el["text"]) for el in new), expected["text_characters"])
            for element in new:
                element.pop("role")
            self.assertEqual(new, old)


if __name__ == "__main__":
    unittest.main()
