from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

LAYOUTS = Path(__file__).resolve().parents[1] / "gnome-extension/saturn@chaayyn.github.com/layouts.js"


@pytest.mark.skipif(shutil.which("gjs") is None, reason="gjs absent")
def test_geometry(tmp_path: Path) -> None:
    script = tmp_path / "run.js"
    script.write_text(f"""
import {{LAYOUTS, next, place, snapZone}} from 'file://{LAYOUTS}';
const area = {{x: 100, y: 32, width: 1280, height: 768}};
const all = Object.fromEntries(Object.entries(LAYOUTS).map(([id, each]) => [id, place(area, each.rect, 8)]));
const screen = {{x: 1920, y: 0, width: 1000, height: 600}};
print(JSON.stringify({{all, bare: place(area, LAYOUTS.left.rect, 0),
    cycle: ['left', 'third-left', 'two-thirds-left', 'right', null].map(last => next('left', last)),
    alone: next('center', 'center'),
    zones: [[1921, 300], [1921, 20], [2919, 590], [2400, 2], [2400, 300], [10, 10], [2919, 300]].map(([x, y]) => snapZone(screen, x, y))}}));
""")
    done = subprocess.run(["gjs", "-m", str(script)], capture_output=True, text=True, timeout=30)
    data = json.loads(done.stdout)
    rects = data["all"]
    assert data["bare"] == {"x": 100, "y": 32, "width": 640, "height": 768}
    left, right = rects["left"], rects["right"]
    # 8 pixels entre les deux, et autour.
    assert left["x"] == 108 and left["y"] == 40 and right["x"] - (left["x"] + left["width"]) == 8
    assert right["x"] + right["width"] == 100 + 1280 - 8 and left["height"] == 768 - 16
    for first, second in (("third-left", "third-center"), ("third-center", "third-right"), ("top-left", "top-right"), ("two-thirds-left", "third-right")):
        assert rects[second]["x"] - (rects[first]["x"] + rects[first]["width"]) == 8, (first, second)
    assert rects["bottom-left"]["y"] - (rects["top-left"]["y"] + rects["top-left"]["height"]) == 8
    for rect in rects.values():  # jamais hors de la zone de travail
        assert rect["x"] >= 100 and rect["y"] >= 32 and rect["x"] + rect["width"] <= 1380 and rect["y"] + rect["height"] <= 800
    assert data["cycle"] == ["third-left", "two-thirds-left", "left", "left", "left"] and data["alone"] == "center"
    assert data["zones"] == ["left", "top-left", "bottom-right", "maximize", None, None, "right"]
