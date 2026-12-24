"""PackFit domain model: SKUs, packaging BOM, cartons and project state.

Everything is a plain dataclass so a whole project can be stored as one JSON
document (guest session or the signed-in user's private cloud folder).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

# PPWR three-level packaging classification (Art. 3).
LAYERS = ('sales', 'grouped', 'transport')
LAYER_LABELS = {'sales': '銷售包裝', 'grouped': '集合包裝', 'transport': '運輸包裝'}
LAYER_FROM_LABEL = {v: k for k, v in LAYER_LABELS.items()}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class Dims:
    """Outside dimensions in centimetres."""
    l: float
    w: float
    h: float

    @property
    def volume_l(self) -> float:
        return self.l * self.w * self.h / 1000.0

    def as_tuple(self) -> tuple[float, float, float]:
        return (self.l, self.w, self.h)

    def label(self) -> str:
        fmt = lambda v: f'{v:g}'
        return f'{fmt(self.l)}×{fmt(self.w)}×{fmt(self.h)}'


@dataclass
class Material:
    code: str
    name: str
    family: str            # paper / plastic / eps / pulp / composite / other ...
    recyclable: bool       # material-level recyclability assumption (editable)
    epr_rate: float = 0.0  # illustrative EPR fee, NT$ per kg
    note: str = ''


@dataclass
class Component:
    """One line of a packaging BOM."""
    item_code: str         # ERP packaging-material item number
    name: str
    material: str          # Material.code
    layer: str             # sales / grouped / transport
    weight_g: float        # weight of ONE piece
    qty: float = 1.0       # pieces per packaging unit of that layer
    unit_cost: float = 0.0 # NT$ per piece
    version: str = 'v1'
    supplier: str = ''
    test_report: str = ''

    @property
    def total_weight_g(self) -> float:
        return self.weight_g * self.qty


@dataclass
class Carton:
    """`inner` keeps its name for saved projects; it holds the carton's nominal
    dimensions. Packing reserves CLEARANCE_CM on every axis (see packing.py)."""
    code: str
    name: str
    inner: Dims
    weight_g: float
    unit_cost: float
    custom: bool = False
    material: str = 'CORR'


@dataclass
class Scheme:
    """A packaging option for one SKU."""
    scheme_id: str
    sku: str
    name: str
    sales_box: Dims                    # outside dims of one sales package
    components: list[Component] = field(default_factory=list)
    carton_code: str = ''              # transport carton from the library
    units_per_carton: int = 0          # 0 = compute the maximum that fits
    status: str = 'draft'              # draft / approved / needs_review
    approved_by: str = ''
    approved_at: str = ''
    drop_test_passed: bool = False
    note: str = ''


@dataclass
class SKU:
    sku: str
    name: str
    product: Dims
    product_weight_g: float
    fragility: str = '中'
    eu_annual_units: int = 0
    channel: str = '經銷商'
    food_contact: bool = False
    upright: bool = False              # keep the sales box standing (e.g. fans)
    top_clear: bool = False            # nothing may rest on top of this box


@dataclass
class Freight:
    container_cost: float = 90_000.0   # NT$ per 40' container (assumption)
    usable_m3: float = 65.0            # practical loading volume


@dataclass
class Project:
    company: str
    skus: list[SKU]
    materials: list[Material]
    cartons: list[Carton]
    schemes: list[Scheme]
    freight: Freight = field(default_factory=Freight)
    regulation_version: str = 'PPWR-2026.12'
    audit: list[dict[str, Any]] = field(default_factory=list)

    # ---- lookups -------------------------------------------------------
    def material(self, code: str) -> Material:
        for m in self.materials:
            if m.code == code:
                return m
        raise KeyError(f'找不到材質代碼 {code}')

    def carton(self, code: str) -> Carton:
        for c in self.cartons:
            if c.code == code:
                return c
        raise KeyError(f'找不到外箱代碼 {code}')

    def sku(self, code: str) -> SKU:
        for s in self.skus:
            if s.sku == code:
                return s
        raise KeyError(f'找不到料號 {code}')

    def scheme(self, scheme_id: str) -> Scheme:
        for s in self.schemes:
            if s.scheme_id == scheme_id:
                return s
        raise KeyError(f'找不到方案 {scheme_id}')

    def schemes_for(self, sku: str) -> list[Scheme]:
        return [s for s in self.schemes if s.sku == sku]

    def log(self, user: str, action: str, **detail: Any) -> None:
        self.audit.append({'time': now_iso(), 'user': user, 'action': action, **detail})

    # ---- JSON ------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> 'Project':
        dims = lambda x: Dims(**x)
        return cls(
            company=d.get('company', ''),
            skus=[SKU(**{**s, 'product': dims(s['product'])}) for s in d.get('skus', [])],
            materials=[Material(**m) for m in d.get('materials', [])],
            cartons=[Carton(**{**c, 'inner': dims(c['inner'])}) for c in d.get('cartons', [])],
            schemes=[Scheme(**{**s, 'sales_box': dims(s['sales_box']),
                               'components': [Component(**c) for c in s.get('components', [])]})
                     for s in d.get('schemes', [])],
            freight=Freight(**d.get('freight', {})),
            regulation_version=d.get('regulation_version', 'PPWR-2026.12'),
            audit=list(d.get('audit', [])),
        )
