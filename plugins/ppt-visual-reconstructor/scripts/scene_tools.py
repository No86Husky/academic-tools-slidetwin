"""Local expansion and quality checks for portable SlideTwin scene plans."""
from __future__ import annotations

import copy
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image


def reserve_directory(output: Path) -> None:
    """Claim an empty output atomically, including concurrent CLI and MCP calls."""
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise FileExistsError(f"Choose a fresh output directory: {output}")
    (output / ".slidetwin-run").touch(exist_ok=False)


def merged(base, overlay):
    if not isinstance(base, dict) or not isinstance(overlay, dict):
        return copy.deepcopy(overlay)
    result = copy.deepcopy(base)
    for key, item in overlay.items():
        result[key] = merged(result.get(key), item)
    return result


def expand_scene(plan: dict, path: Path, warnings: list[str]) -> dict:
    """Expand optional shared styles, template fields and named local assets once."""
    result = copy.deepcopy(plan)
    theme = {}
    if "theme_file" in result:
        theme_path = (path.parent / result.pop("theme_file")).resolve()
        theme = json.loads(theme_path.read_text(encoding="utf-8-sig"))
        if not isinstance(theme, dict):
            raise ValueError("theme_file must contain an object")
        for asset in theme.get("assets", {}).values():
            if asset.get("type") == "file":
                asset["path"] = str((theme_path.parent / asset["path"]).resolve())

    styles = merged(theme.get("styles", {}), result.pop("styles", {}))
    assets = merged(theme.get("assets", {}), result.pop("assets", {}))
    mode = result.get("typography", theme.get("typography", "normalize" if styles else "preserve"))
    if mode not in {"preserve", "normalize"}:
        raise ValueError("typography must be preserve or normalize")
    transcripts = {}
    if "text_file" in result:
        transcripts = json.loads((path.parent / result.pop("text_file")).read_text(encoding="utf-8-sig"))
    groups = defaultdict(list)
    expanded = []
    for raw in result.get("elements", []):
        if not isinstance(raw, dict):
            raise ValueError("Every scene element must be an object")
        key = raw.get("style")
        if key is not None and key not in styles:
            raise ValueError(f"Unknown style: {key}")
        obj = merged(styles.get(key, {}), raw)
        obj.pop("style", None)
        if "box" in obj:
            if "bounds_px" in obj:
                raise ValueError("Specify box or bounds_px only")
            obj["bounds_px"] = obj.pop("box")
        if "text_ref" in obj:
            ref = obj.pop("text_ref")
            if "text" in obj or not isinstance(transcripts.get(ref), str):
                raise ValueError(f"Missing or conflicting text_ref: {ref}")
            obj["text"] = transcripts[ref]
        if "icon" in obj:
            if "source" in obj or "asset" in obj:
                raise ValueError("Use either an explicit icon or an asset")
            obj["source"] = {"type": "icon", "name": obj.pop("icon")}
            obj.setdefault("role", "icon")
        if "asset" in obj:
            asset = obj.pop("asset")
            if asset not in assets:
                raise ValueError(f"Unknown asset: {asset}")
            obj["source"] = merged(assets[asset], obj.get("source", {}))
        if "kind" not in obj:
            if "text" in obj:
                obj["kind"] = "text"
            elif "source" in obj:
                obj["kind"] = "image"
            elif "points_px" in obj:
                obj["kind"] = "line"
            elif "shape_type" in obj:
                obj["kind"] = "shape"
        kind = obj.get("kind")
        if kind == "text":
            font = obj.setdefault("font", {})
            font.setdefault("family", "Microsoft YaHei")
            font.setdefault("size_pt", 18)
            size = float(font["size_pt"])
            if not math.isfinite(size) or size <= 0 or not str(font["family"]).strip():
                raise ValueError(f"Invalid font for {obj.get('id')}")
            role = obj.get("role", key)
            if role:
                obj["role"] = role
            if role and not any(obj.get(k) for k in ("keep_style", "guide_only", "exclude_from_final")):
                groups[role].append(obj)
            obj.setdefault("classification", "native_text")
        if kind in {"line", "shape"}:
            obj.setdefault("classification", "native_shape")
            if kind == "shape":
                obj.setdefault("shape_type", "rectangle")
        if kind == "image":
            source = obj.get("source", {})
            svg = source.get("type") == "icon" or (
                source.get("type") == "file" and Path(source.get("path", "")).suffix.lower() == ".svg")
            if source.get("type") == "icon":
                _, _, w, h = obj["bounds_px"]
                if w != h:
                    x, y = obj["bounds_px"][:2]
                    side = min(w, h)
                    obj["bounds_px"] = [x + (w-side)/2, y + (h-side)/2, side, side]
            obj["classification"] = "svg_object" if svg else "raster_picture"
        obj["editable"] = kind in {"text", "shape", "line"} and bool(obj.get("editable", True))
        expanded.append(obj)

    # Limit snap-to-peer changes to explicitly related objects. Do not mix roles.
    for role, peers in groups.items():
        fonts = [p["font"] for p in peers]
        for field in ("family", "family_east_asian", "family_latin", "bold", "size_pt"):
            values = [f.get(field, False if field == "bold" else f["family"]) for f in fonts]
            if len(set(values)) <= 1:
                continue
            target, support = Counter(values).most_common(1)[0]
            if field == "size_pt":
                sizes = list(map(float, values))
                if max(sizes) - min(sizes) > 1.0:
                    # A long heading may have been squeezed into a narrow box.
                    # Identify the outlier for local review rather than resizing it blindly.
                    frequent, count = Counter(sizes).most_common(1)[0]
                    outliers = [obj["id"] for obj, size in zip(peers, sizes) if size != frequent]
                    hint = ""
                    if count * 2 > len(sizes):
                        hint = f". Check {', '.join(map(str, outliers[:3]))} against {frequent:g} pt peers"
                    warnings.append(f"{role}: review size range {min(sizes):g}-{max(sizes):g} pt{hint}")
                    continue
                target = statistics.median(sizes)
            elif support * 2 <= len(peers):
                warnings.append(f"{role}: ambiguous {field}, verify against template")
                continue
            if mode == "normalize":
                for font in fonts:
                    font[field] = target
            else:
                warnings.append(f"{role}: inconsistent {field}")
    if "elements" in result:
        result["elements"] = expanded
    return result


def asset_file(directory: Path, name: str, index: int, used: set[str]) -> Path:
    """Never share output paths, including Windows case folding and reserved names."""
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.")[:72].rstrip(".")
    if not stem or re.match(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\.|$)", stem, re.I):
        stem = f"asset-{index}"
    candidate = stem
    while candidate.casefold() in used:
        candidate += f"-{index}"
    used.add(candidate.casefold())
    return directory / f"{candidate}.png"


def check_picture(obj, path, slide, warnings):
    if path.suffix.lower() == ".svg":
        return
    with Image.open(path) as source:
        w, h = source.size
    _, _, tw, th = obj["bounds_px"]
    factor = max(tw / w, th / h)
    ppi = 72 * min(w * slide["width_px"] / (tw * slide["width_pt"]),
                   h * slide["height_px"] / (th * slide["height_pt"]))
    obj["source"]["pixels"] = [w, h]
    obj["source"]["effective_ppi"] = round(ppi, 1)
    if factor > 1.05 or (obj.get("role") == "icon" and (min(w, h) < 64 or ppi < 150)):
        warnings.append(f"{obj['id']}: raster {w}x{h}, {ppi:.0f} ppi. Prefer matching SVG or higher-resolution original.")
    if abs(w * th / (h * tw) - 1) > 0.05:
        warnings.append(f"{obj['id']}: image aspect ratio differs from target bounds")


def write_icon(obj, directory, cache):
    name = obj["source"]["name"]
    color = obj.get("color", "#17365D")
    if not re.fullmatch("#[A-Fa-f0-9]{6}", color):
        raise ValueError("Icon color must use #RRGGBB")
    if (name, color) not in cache:
        icons = json.loads(Path(__file__).with_name("icons.json").read_text(encoding="utf-8"))
        if name not in icons:
            raise ValueError(f"Unknown built-in icon: {name}")
        file = directory / f"{name}-{color[1:].lower()}.svg"
        file.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 24 24">'
            f'<path fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" '
            f'stroke-linejoin="round" d="{icons[name]}"/></svg>', encoding="utf-8")
        cache[name, color] = file
    return cache[name, color]


def layout_groups(elements: list, warnings: list) -> None:
    """Apply only declared alignments; warn on accidental overlap of text boxes."""
    rows = defaultdict(list)
    texts = []
    for obj in elements:
        if obj.get("guide_only") or obj.get("exclude_from_final") or obj["kind"] == "line":
            continue
        if obj.get("align_row"):
            rows[obj["align_row"]].append(obj)
        if obj["kind"] == "text":
            texts.append(obj)
    order = [e for e in elements if not e.get("guide_only") and not e.get("exclude_from_final")]
    by_group = defaultdict(list)
    for pos, obj in enumerate(order):
        if obj.get("group"):
            by_group[obj["group"]].append(pos)
    for name, positions in by_group.items():
        if positions[-1] - positions[0] + 1 != len(positions):
            warnings.append(f"{name}: interleaved layers left ungrouped to keep stacking order")
            for pos in positions:
                order[pos].pop("group", None)
    for row, peers in rows.items():
        ys = [p["bounds_px"][1] for p in peers]
        if max(ys) - min(ys) > 6:
            warnings.append(f"{row}: large row variation, verify alignment")
            continue
        for obj in peers:
            obj["bounds_px"][1] = statistics.median(ys)
    for i, a in enumerate(texts):
        x, y, w, h = a["bounds_px"]
        for b in texts[i + 1:]:
            u, v, r, s = b["bounds_px"]
            area = max(0, min(x+w, u+r) - max(x, u)) * max(0, min(y+h, v+s) - max(y, v))
            if area > min(w*h, r*s) * 0.1:
                warnings.append(f"{a['id']} / {b['id']}: check overlapping text boxes")
