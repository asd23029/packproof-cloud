"""3D packing heuristics for carton selection.

* Identical units (one SKU): try all six orientations of a uniform grid.
* Mixed orders: extreme-point placement with first-fit-decreasing ordering,
  in the spirit of the constructive heuristics built on Martello, Pisinger &
  Vigo (2000).  The heuristic requires every box to rest on the floor or on
  boxes below covering at least 70 % of its base.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import permutations

from .domain import Carton, Dims

EPS = 1e-6


@dataclass
class Placement:
    label: str
    x: float
    y: float
    z: float
    l: float
    w: float
    h: float

    @property
    def volume_l(self) -> float:
        return self.l * self.w * self.h / 1000.0


def orientations(d: Dims) -> list[tuple[float, float, float]]:
    seen, out = set(), []
    for o in permutations(d.as_tuple()):
        if o not in seen:
            seen.add(o)
            out.append(o)
    return out


def grid_fit(item: Dims, inner: Dims) -> tuple[int, tuple[float, float, float], tuple[int, int, int]]:
    """Maximum identical boxes in a uniform grid; returns (count, orientation, grid)."""
    best = (0, item.as_tuple(), (0, 0, 0))
    for o in orientations(item):
        nx = int((inner.l + EPS) // o[0])
        ny = int((inner.w + EPS) // o[1])
        nz = int((inner.h + EPS) // o[2])
        n = nx * ny * nz
        if n > best[0]:
            best = (n, o, (nx, ny, nz))
    return best


def grid_placements(item: Dims, inner: Dims, count: int, label: str = '') -> list[Placement]:
    n, o, (nx, ny, nz) = grid_fit(item, inner)
    out: list[Placement] = []
    for k in range(nz):
        for j in range(ny):
            for i in range(nx):
                if len(out) >= min(n, count):
                    return out
                out.append(Placement(label, i * o[0], j * o[1], k * o[2], *o))
    return out


def empty_space_ratio(outer_volume_l: float, content_volume_l: float) -> float:
    """PPWR Art. 24(3): (outer volume - sales packaging volume) / outer volume."""
    if outer_volume_l <= 0:
        raise ValueError('外箱體積必須大於 0')
    return max(0.0, (outer_volume_l - content_volume_l) / outer_volume_l)


def design_custom_carton(item: Dims, units: int, clearance_cm: float = 2.0,
                         keep_upright: bool = True) -> tuple[Dims, tuple[int, int, int]]:
    """Smallest outer box (by volume) for `units` identical boxes in a grid.

    `clearance_cm` is added once to each dimension for flaps / wall tolerance.
    With `keep_upright` the sales box keeps its height axis vertical.
    """
    if units < 1:
        raise ValueError('每箱件數至少為 1')
    if keep_upright:
        footprints = {(item.l, item.w), (item.w, item.l)}
        opts = [(a, b, item.h) for a, b in footprints]
    else:
        opts = orientations(item)
    best: tuple[tuple[float, float], Dims, tuple[int, int, int]] | None = None
    for a in range(1, units + 1):
        if units % a:
            continue
        for b in range(1, units // a + 1):
            if (units // a) % b:
                continue
            c = units // a // b
            for o in opts:
                l, w, h = (round(a * o[0] + clearance_cm, 1), round(b * o[1] + clearance_cm, 1),
                           round(c * o[2] + clearance_cm, 1))
                if w > l:
                    l, w, a2, b2 = w, l, b, a
                else:
                    a2, b2 = a, b
                d = Dims(l, w, h)
                key = (round(d.volume_l, 6), d.h)   # smallest volume, then lowest
                if best is None or key < best[0]:
                    best = (key, d, (a2, b2, c))
    assert best is not None
    return best[1], best[2]


# ---------------------------------------------------------------- mixed orders
@dataclass
class OrderLine:
    label: str
    box: Dims
    qty: int


def _overlap(a: Placement, x, y, z, l, w, h) -> bool:
    return (x < a.x + a.l - EPS and a.x < x + l - EPS and
            y < a.y + a.w - EPS and a.y < y + w - EPS and
            z < a.z + a.h - EPS and a.z < z + h - EPS)


def _supported(placed: list[Placement], x, y, z, l, w) -> bool:
    if z < EPS:
        return True
    area = 0.0
    for p in placed:
        if abs(p.z + p.h - z) > EPS:
            continue
        ox = max(0.0, min(x + l, p.x + p.l) - max(x, p.x))
        oy = max(0.0, min(y + w, p.y + p.w) - max(y, p.y))
        area += ox * oy
    return area >= 0.7 * l * w - EPS


def pack_mixed(lines: list[OrderLine], inner: Dims) -> list[Placement] | None:
    """Extreme-point packing; returns placements or None when not everything fits."""
    items = [(ln.label, ln.box) for ln in lines for _ in range(int(ln.qty))]
    items.sort(key=lambda t: (t[1].volume_l, max(t[1].as_tuple())), reverse=True)
    placed: list[Placement] = []
    points = [(0.0, 0.0, 0.0)]
    for label, box in items:
        done = False
        for (x, y, z) in sorted(points, key=lambda p: (p[2], p[1], p[0])):
            for (l, w, h) in orientations(box):
                if x + l > inner.l + EPS or y + w > inner.w + EPS or z + h > inner.h + EPS:
                    continue
                if any(_overlap(p, x, y, z, l, w, h) for p in placed):
                    continue
                if not _supported(placed, x, y, z, l, w):
                    continue
                placed.append(Placement(label, x, y, z, l, w, h))
                points.remove((x, y, z))
                points.extend([(x + l, y, z), (x, y + w, z), (x, y, z + h)])
                done = True
                break
            if done:
                break
        if not done:
            return None
    return placed


@dataclass
class CartonChoice:
    carton: Carton
    placements: list[Placement]
    content_l: float

    @property
    def esr(self) -> float:
        return empty_space_ratio(self.carton.inner.volume_l, self.content_l)


def choose_carton(lines: list[OrderLine], cartons: list[Carton]) -> CartonChoice | None:
    """Smallest library carton that holds the whole order (custom cartons skipped)."""
    content = sum(ln.box.volume_l * ln.qty for ln in lines)
    for c in sorted((c for c in cartons if not c.custom), key=lambda c: c.inner.volume_l):
        if c.inner.volume_l + EPS < content:
            continue
        placed = pack_mixed(lines, c.inner)
        if placed is not None:
            return CartonChoice(c, placed, content)
    return None
