"""Draws docs/layout_to_scale.png: the A3 mat with every part at its real size, as the demo
ends: 2 plain parts on OK spots, 2 rejects and the odd part on tray spots. The free spots are
dotted, and the two places where the judge puts new parts are outlined.

    uv run python docs/make_layout.py

Everything comes from table.json and the simulator's tray size, so it stays true if they change.
"""

import sys
from pathlib import Path

from PIL import ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from print_mat import render_mat
from showme.table import load_table, ok_slots, tray_slots

DPI = 60
TRAY = {"xy": [0.18, -0.08], "half_size": 0.055}  # show_sim.py TRAY_START, TRAY_HALF
TRAY_WALL = 0.002
LOOSE = [(0.145, 0.012), (0.200, 0.012)]           # where the judge puts new parts (sim-demo)


def main() -> None:
    table = load_table()
    img = render_mat(DPI, table).convert("RGB")
    d = ImageDraw.Draw(img)
    mat = table["mat"]
    w_mm, h_mm = mat["paper_mm"]
    x0, x1 = mat["paper_x"]
    half_y = w_mm / 2000
    px_per_m = img.width / (2 * half_y)

    def at(x, y):
        return (half_y - y) * px_per_m, (x1 - x) / (x1 - x0) * img.height

    def square(x, y, half, fill=None, outline=None, width=1):
        (a, b), (c, e) = at(x + half, y + half), at(x - half, y - half)
        d.rectangle([a, b, c, e], fill=fill, outline=outline, width=width)

    parts = table["parts"]
    rgb = lambda c: tuple(round(v * 255) for v in c)
    cube, mark = table["block_height"] / 2, parts["mark_side"] / 2
    green, edge = rgb(parts["colour_rgb"]), "black"

    def part(x, y, m=None):
        square(x, y, cube, fill=green, outline=edge)
        if m:
            square(x, y, mark, fill=rgb(parts["mark_rgb"][m]))

    def free(x, y, label=""):
        (a, b), (c, e) = at(x + cube, y + cube), at(x - cube, y - cube)
        for i in range(int(a), int(c), 8):  # dotted outline
            d.line([(i, b), (min(i + 4, c), b)], fill="grey")
            d.line([(i, e), (min(i + 4, c), e)], fill="grey")
        for j in range(int(b), int(e), 8):
            d.line([(a, j), (a, min(j + 4, e))], fill="grey")
            d.line([(c, j), (c, min(j + 4, e))], fill="grey")
        if label:
            d.text(((a + c) / 2, (b + e) / 2), label, fill="grey", anchor="mm", font=ImageFont.load_default(size=13))

    square(*TRAY["xy"], TRAY["half_size"] + TRAY_WALL, outline=rgb(parts["tray_rgb"]), width=4)
    tray = tray_slots(TRAY, table)
    for (x, y), m in zip(tray[:3], ("red", "red", "blue")):
        part(x, y, m)
    free(*tray[3], "free")
    ok = ok_slots(table)
    for x, y in ok[:2]:
        part(x, y)
    for x, y in ok[2:]:
        free(x, y, "free")
    for x, y in LOOSE:
        free(x, y, "new part")
    font = ImageFont.load_default(size=16)
    d.text((10, img.height - 24), f"To scale: A3 mat {w_mm} x {h_mm} mm, parts 40 mm, tray 114 mm outside. "
           "End of the demo: 2 plain on OK, 2 red + 1 blue in the tray.", fill="black", font=font)
    out = Path(__file__).with_name("layout_to_scale.png")
    img.save(out)
    print(out)


if __name__ == "__main__":
    main()
