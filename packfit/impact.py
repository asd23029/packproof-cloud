"""Change-impact analysis: which SKUs are affected when a packaging item changes."""
from __future__ import annotations

from dataclasses import dataclass, replace
from copy import deepcopy

from .domain import Project
from .evaluate import evaluate


@dataclass
class Impact:
    sku: str
    scheme_id: str
    scheme_name: str
    status: str
    screen_before: str
    screen_after: str
    share_before: float
    share_after: float
    weight_before: float
    weight_after: float
    cost_before: float
    cost_after: float


def usages(project: Project, item_code: str) -> list[tuple[str, str]]:
    return [(s.sku, s.scheme_id) for s in project.schemes
            if any(c.item_code == item_code for c in s.components)]


def _bump(version: str) -> str:
    digits = ''.join(ch for ch in version if ch.isdigit())
    return f'v{int(digits) + 1}' if digits else 'v2'


def preview(project: Project, item_code: str, **changes) -> list[Impact]:
    """Evaluate every scheme that uses `item_code` before and after `changes`."""
    after = deepcopy(project)
    apply_change(after, item_code, user='preview', **changes)
    out = []
    for sku, sid in usages(project, item_code):
        b = evaluate(project, project.scheme(sid))
        a = evaluate(after, after.scheme(sid))
        out.append(Impact(sku, sid, b.scheme.name, b.scheme.status, b.screen, a.screen,
                          b.recyclable_share, a.recyclable_share, b.sales_weight_g,
                          a.sales_weight_g, b.subtotal, a.subtotal))
    return out


def apply_change(project: Project, item_code: str, user: str, **changes) -> list[str]:
    """Apply a change to every BOM line with `item_code`; flag approved schemes."""
    allowed = {'material', 'weight_g', 'supplier', 'unit_cost', 'test_report', 'name'}
    bad = set(changes) - allowed
    if bad:
        raise ValueError(f'不支援的變更欄位：{", ".join(sorted(bad))}')
    touched = []
    for scheme in project.schemes:
        hit = False
        for i, comp in enumerate(scheme.components):
            if comp.item_code == item_code:
                scheme.components[i] = replace(comp, version=_bump(comp.version), **changes)
                hit = True
        if hit:
            touched.append(scheme.scheme_id)
            if scheme.status == 'approved':
                scheme.status = 'needs_review'
                scheme.drop_test_passed = scheme.drop_test_passed and 'weight_g' not in changes \
                    and 'material' not in changes
    if touched and user != 'preview':
        project.log(user, 'change_item', item_code=item_code, changes=changes, schemes=touched)
    return touched
