"""3D packing heuristics for carton selection.

* Identical units (one SKU): try all six orientations of a uniform grid.
* Mixed orders: extreme-point placement, large boxes first, following the
  problem definition of Martello, Pisinger & Vigo (2000).  Every box rests on
  the floor or is fully supported from below; boxes marked upright keep their
  height axis vertical and nothing rests on boxes marked top_clear.  When an
  order does not fit, the placing sequence is varied and tried again.

Cartons are given by their nominal dimensions; CLEARANCE_CM is reserved on every
axis for wall thickness and handling.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import permutations
import random

from .domain import Carton, Dims

EPS = 1e-6
CLEARANCE_CM = 2.0
PALLET_CM = (120.0, 80.0)                 # EUR pallet
CONTAINER_CM = (1203.0, 235.0, 239.0)     # 40' container, inside


def usable(carton: Dims) -> Dims:
    """Loading space left inside a carton after the clearance."""
    return Dims(max(carton.l - CLEARANCE_CM, 0), max(carton.w - CLEARANCE_CM, 0),
                max(carton.h - CLEARANCE_CM, 0))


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


def orientations(d: Dims, upright: bool = False) -> list[tuple[float, float, float]]:
    seen, out = set(), []
    for o in permutations(d.as_tuple()):
        if upright and o[2] != d.h:
            continue
        if o not in seen:
            seen.add(o)
            out.append(o)
    return out


def grid_fit(item: Dims, inner: Dims, upright: bool = False) -> tuple[int, tuple[float, float, float], tuple[int, int, int]]:
    """Maximum identical boxes in a uniform grid; returns (count, orientation, grid)."""
    best = (0, item.as_tuple(), (0, 0, 0))
    for o in orientations(item, upright):
        nx = int((inner.l + EPS) // o[0])
        ny = int((inner.w + EPS) // o[1])
        nz = int((inner.h + EPS) // o[2])
        n = nx * ny * nz
        if n > best[0]:
            best = (n, o, (nx, ny, nz))
    return best


def grid_placements(item: Dims, inner: Dims, count: int, label: str = '',
                    upright: bool = False) -> list[Placement]:
    n, o, (nx, ny, nz) = grid_fit(item, inner, upright)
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


def design_custom_carton(item: Dims, units: int, clearance_cm: float = CLEARANCE_CM,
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


def per_layer(length: float, width: float, a: float, b: float) -> int:
    """Boxes of footprint a x b in one layer, mixing the two horizontal directions."""
    fl = lambda x, y: int((x + EPS) // y)
    return max(n * fl(width, b) + fl(length - n * a, b) * fl(width, a)
               for n in range(fl(length, a) + 1))


def pallet_layer(carton: Dims) -> int:
    """Cartons per layer on a 120 x 80 cm pallet without overhang."""
    return per_layer(*PALLET_CM, carton.l, carton.w)


def stacked_cartons(carton: Dims) -> int:
    """Upright cartons in a 40' container, stacked in regular layers."""
    return per_layer(CONTAINER_CM[0], CONTAINER_CM[1], carton.l, carton.w) * \
        int((CONTAINER_CM[2] + EPS) // carton.h)


# ---------------------------------------------------------------- mixed orders
@dataclass(frozen=True)
class OrderLine:
    label: str
    box: Dims
    qty: int
    upright: bool = False
    top_clear: bool = False


def _overlap(a: Placement, x, y, z, l, w, h) -> bool:
    return (x < a.x + a.l - EPS and a.x < x + l - EPS and
            y < a.y + a.w - EPS and a.y < y + w - EPS and
            z < a.z + a.h - EPS and a.z < z + h - EPS)


def _supported(placed: list[tuple[Placement, bool]], x, y, z, l, w) -> bool:
    if z < EPS:
        return True
    area = 0.0
    for p, top_clear in placed:
        if abs(p.z + p.h - z) > EPS:
            continue
        ox = min(x + l, p.x + p.l) - max(x, p.x)
        oy = min(y + w, p.y + p.w) - max(y, p.y)
        if ox > EPS and oy > EPS:
            if top_clear:
                return False
            area += ox * oy
    return area >= l * w - 1e-3


def _place(seq: list[OrderLine], inner: Dims, rng: random.Random) -> list[Placement] | None:
    placed: list[tuple[Placement, bool]] = []
    points = [(0.0, 0.0, 0.0)]
    for ln in seq:
        best = None
        for (x, y, z) in points:
            for (l, w, h) in orientations(ln.box, ln.upright):
                if x + l > inner.l + EPS or y + w > inner.w + EPS or z + h > inner.h + EPS:
                    continue
                if any(_overlap(p, x, y, z, l, w, h) for p, _ in placed):
                    continue
                if not _supported(placed, x, y, z, l, w):
                    continue
                key = (z + h if rng.random() < 0.5 else z, x + y, rng.random())
                if best is None or key < best[0]:
                    best = (key, Placement(ln.label, x, y, z, l, w, h))
        if best is None:
            return None
        n = best[1]
        placed.append((n, ln.top_clear))
        new = {(n.x + n.l, n.y, n.z), (n.x, n.y + n.w, n.z), (n.x, n.y, n.z + n.h)}
        for p, _ in placed[:-1]:
            new |= {(p.x + p.l, n.y, n.z), (n.x, p.y + p.w, n.z),
                    (p.x + p.l, p.y, n.z), (p.x, p.y + p.w, n.z)}
        points = sorted(pt for pt in set(points) | new
                        if not any(p.x - EPS <= pt[0] < p.x + p.l - EPS and
                                   p.y - EPS <= pt[1] < p.y + p.w - EPS and
                                   p.z - EPS <= pt[2] < p.z + p.h - EPS for p, _ in placed))
    return [p for p, _ in placed]


def pack_mixed(lines: list[OrderLine], carton: Dims, tries: int = 120,
               seed: int = 1) -> list[Placement] | None:
    """Placements inside `carton`, or None when no sequence tried fits the order."""
    inner = usable(carton)
    items = [ln for ln in lines for _ in range(int(ln.qty))]
    if sum(ln.box.volume_l for ln in items) > inner.volume_l + EPS:
        return None
    for ln in lines:
        if ln.qty and not any(o[0] <= inner.l + EPS and o[1] <= inner.w + EPS and o[2] <= inner.h + EPS
                              for o in orientations(ln.box, ln.upright)):
            return None
    rng = random.Random(seed)
    for t in range(tries):
        seq = sorted(items, key=lambda ln: -ln.box.volume_l * (1 if t == 0 else rng.uniform(0.3, 1.7)))
        placed = _place(seq, inner, rng)
        if placed is not None:
            return placed
    return None


@dataclass
class CartonChoice:
    carton: Carton
    placements: list[Placement]
    content_l: float

    @property
    def esr(self) -> float:
        return empty_space_ratio(self.carton.inner.volume_l, self.content_l)


def choose_carton(lines: list[OrderLine], cartons: list[Carton],
                  pack=pack_mixed) -> CartonChoice | None:
    """Smallest candidate carton that holds the order, i.e. the lowest freight share.

    Cartons designed for a single scheme (custom) are not candidates.  `pack`
    lets the app pass a cached version of pack_mixed.
    """
    content = sum(ln.box.volume_l * ln.qty for ln in lines)
    for c in sorted((c for c in cartons if not c.custom), key=lambda c: c.inner.volume_l):
        placed = pack(lines, c.inner)
        if placed is not None:
            return CartonChoice(c, placed, content)
    return None
