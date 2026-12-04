"""One-off: recreate aidjobs-logo.svg from the approved JPG. Not imported by the app."""
from __future__ import annotations

import re
from collections import deque
from pathlib import Path

import vtracer
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "apps/frontend/public/brand/aidjobs-logo.jpg"
OUT = ROOT / "apps/frontend/public/brand/aidjobs-logo.svg"
TMP = ROOT / "apps/frontend/public/brand/_tmp-magenta.png"


def is_magenta(fill: str | None) -> bool:
    if not fill:
        return False
    m = re.match(r"#([0-9a-fA-F]{6})$", fill)
    if not m:
        return False
    hx = m.group(1)
    r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
    return r > 200 and g < 80 and b > 200


def strip_magenta_paths(svg_text: str) -> str:
    def drop(m: re.Match[str]) -> str:
        s = m.group(0)
        fm = re.search(r'fill="([^"]*)"', s)
        if fm and is_magenta(fm.group(1)):
            return ""
        return s

    cleaned = re.sub(r"<path[^>]*/>", drop, svg_text)
    return cleaned.replace('fill="#FF00FF"', 'fill="none"')


def main() -> None:
    img = Image.open(SRC).convert("RGBA")
    pixels = img.load()
    w, h = img.size
    corners = [pixels[0, 0], pixels[w - 1, 0], pixels[0, h - 1], pixels[w - 1, h - 1]]
    bg = tuple(sum(c[i] for c in corners) // 4 for i in range(3))
    thresh = 35

    clean = img.copy()
    cp = clean.load()
    for y in range(h):
        for x in range(w):
            r, g, b, _a = cp[x, y]
            is_dark = r < 60 and g < 60 and b < 60
            is_coral = r > 150 and g < 160 and b < 140 and (r - g) > 20 and (r - b) > 40
            is_peach = (
                abs(r - bg[0]) < thresh
                and abs(g - bg[1]) < thresh
                and abs(b - bg[2]) < thresh
            )
            if is_dark:
                cp[x, y] = (20, 20, 20, 255)
            elif is_coral:
                cp[x, y] = (217, 136, 119, 255)
            elif is_peach:
                cp[x, y] = (252, 225, 212, 255)
            elif r + g + b < 220:
                cp[x, y] = (20, 20, 20, 255)
            else:
                cp[x, y] = (0, 0, 0, 0)

    visited = [[False] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque([(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)])
    while q:
        x, y = q.popleft()
        if x < 0 or y < 0 or x >= w or y >= h or visited[y][x]:
            continue
        visited[y][x] = True
        r, g, b, a = cp[x, y]
        if a == 0:
            continue
        if abs(r - bg[0]) < thresh and abs(g - bg[1]) < thresh and abs(b - bg[2]) < thresh:
            cp[x, y] = (0, 0, 0, 0)
            q.extend([(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)])

    flat = Image.new("RGB", clean.size, (255, 0, 255))
    flat.paste(clean, mask=clean.split()[3])
    flat.save(TMP)

    config = vtracer.Config(
        clustering="color-cluster",
        hierarchical="stacked",
        mode="spline",
        filter_speckle=4,
        color_precision=6,
        layer_difference=12,
        corner_threshold=60,
        length_threshold=4.0,
        max_iterations=10,
        splice_threshold=45,
        path_precision=3,
    )
    vtracer.convert_file(str(TMP), str(OUT), config)
    OUT.write_text(strip_magenta_paths(OUT.read_text(encoding="utf-8")), encoding="utf-8")
    TMP.unlink(missing_ok=True)
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
