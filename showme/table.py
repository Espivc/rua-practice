"""The table: settings from table.json, and turning overhead-camera pixels into table positions.

Four magenta dot stickers at known table positions are found in the overhead image;
from them we fit a homography (a 3x3 matrix) that maps any pixel on the table plane to
a table position in metres. The same code works on the simulator and the real table.
"""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

TABLE_FILE = Path(__file__).resolve().parent.parent / "table.json"


def load_table(path: Path = TABLE_FILE) -> dict:
    return json.loads(path.read_text())


def find_markers(rgb: np.ndarray) -> list[tuple[float, float]]:
    """Pixel centres of the 4 magenta dots, ordered top-left, top-right, bottom-right, bottom-left."""
    r, g, b = (rgb[..., i].astype(int) for i in range(3))
    mask = (r > 150) & (b > 150) & (g < 110) & (r - g > 90) & (b - g > 90)
    ys, xs = np.nonzero(mask)
    if len(xs) < 40:
        raise ValueError("Can't see the 4 magenta dots in the overhead image. Check the camera and lighting.")
    cx, cy = xs.mean(), ys.mean()
    corners = []
    for left, upper in ((True, True), (False, True), (False, False), (True, False)):
        pick = ((xs < cx) == left) & ((ys < cy) == upper)
        if pick.sum() < 10:
            raise ValueError("Found magenta pixels but not one dot in each corner of the image.")
        corners.append((float(xs[pick].mean()), float(ys[pick].mean())))
    return corners


def homography(src: list[tuple[float, float]], dst: list[tuple[float, float]]) -> np.ndarray:
    """The 3x3 matrix H with dst ~ H @ src, from 4 point pairs."""
    rows = []
    for (x, y), (u, v) in zip(src, dst, strict=True):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y, -u])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y, -v])
    _, _, vt = np.linalg.svd(np.array(rows, float))
    h = vt[-1].reshape(3, 3)
    return h / h[2, 2]


def _apply(h: np.ndarray, x: float, y: float) -> tuple[float, float]:
    p = h @ np.array([x, y, 1.0])
    return float(p[0] / p[2]), float(p[1] / p[2])


@dataclass
class TableMap:
    """Pixel <-> table position for one camera placement."""

    to_table: np.ndarray
    to_pixel: np.ndarray
    camera_xy: tuple[float, float]
    camera_height: float
    width: int
    height: int

    @classmethod
    def from_image(cls, rgb: np.ndarray, table: dict | None = None) -> "TableMap":
        table = table or load_table()
        pixels = find_markers(rgb)
        spots = [tuple(p) for p in table["markers_image_order"]]
        return cls(to_table=homography(pixels, spots), to_pixel=homography(spots, pixels),
                   camera_xy=tuple(table["camera_xy"]), camera_height=float(table["camera_height"]),
                   width=rgb.shape[1], height=rgb.shape[0])

    def pixel_to_table(self, u: float, v: float, object_height: float = 0.0) -> tuple[float, float]:
        """Table position under pixel (u, v).

        A point seen on top of an object `object_height` tall looks further from the
        spot below the camera than it is; this pulls it back (parallax correction).
        """
        x, y = _apply(self.to_table, u, v)
        k = 1 - object_height / self.camera_height
        cx, cy = self.camera_xy
        return cx + (x - cx) * k, cy + (y - cy) * k

    def table_to_pixel(self, x: float, y: float) -> tuple[float, float]:
        return _apply(self.to_pixel, x, y)

    def point_to_table(self, point_yx_1000: list[float], object_height: float = 0.0) -> tuple[float, float]:
        """Gemini's [y, x] point, each 0-1000 across the image, to a table position."""
        y, x = point_yx_1000
        return self.pixel_to_table(x / 1000 * self.width, y / 1000 * self.height, object_height)


def in_safe_box(x: float, y: float, table: dict | None = None) -> bool:
    box = (table or load_table())["safe_box"]
    return box["x"][0] <= x <= box["x"][1] and box["y"][0] <= y <= box["y"][1]
