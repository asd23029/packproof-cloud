"""Versioned PPWR parameters and grade thresholds.

The design-for-recycling criteria and the empty-space-ratio methodology are
still being completed through EU delegated / implementing acts, so every
threshold lives here as data.  When the acts are published, edit this table
(or the settings page) and recompute every SKU.
"""
from __future__ import annotations

from dataclasses import dataclass

REGULATION = 'Regulation (EU) 2025/40 (PPWR)'


@dataclass(frozen=True)
class GradeBand:
    grade: str
    min_share: float


# Annex II Table 3 recyclability performance grades (by weight).
GRADES = (GradeBand('A', 0.95), GradeBand('B', 0.80), GradeBand('C', 0.70))

MAX_EMPTY_SPACE_RATIO = 0.50     # Art. 24: grouped / transport / e-commerce packaging
TARGET_EMPTY_SPACE_RATIO = 0.40  # internal buffer used for recommendations

MILESTONES = (
    ('2026-08-12', '規則開始適用；食品接觸包裝 PFAS 限制', 'Art. 5'),
    ('2028-08-12', '調和材質標示（依實施細則公布時點）', 'Art. 12'),
    ('2030-01-01', '可回收等級須達 A／B／C', 'Art. 6'),
    ('2030-01-01', '集合、運輸、電商包裝空隙率上限 50%', 'Art. 24'),
    ('2030-01-01', '包裝重量與體積最小化', 'Art. 10'),
    ('2038-01-01', '僅等級 A 或 B 可上市', 'Art. 6'),
)

# Materials that commonly lower recyclability and deserve a design warning.
WATCH_FAMILIES = {
    'eps': '發泡聚苯乙烯（EPS）緩衝，回收性偏低',
    'composite': '複合／覆膜材質，難以分離回收',
}


def grade_for(share: float) -> str:
    """Return A/B/C, or '未達 C' when below the 70 % minimum."""
    for band in GRADES:
        if share >= band.min_share - 1e-9:
            return band.grade
    return '未達 C'
