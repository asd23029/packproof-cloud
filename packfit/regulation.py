"""Versioned PPWR parameters.

The design-for-recycling criteria and the empty-space methodology are still
being completed through EU delegated / implementing acts, so every threshold
lives here as data.  RECYCLABLE_SCREEN is the team's own screening threshold for
the recyclable share by weight; it is not a PPWR performance grade.
"""
from __future__ import annotations

REGULATION = 'Regulation (EU) 2025/40（PPWR）'

MAX_EMPTY_SPACE_RATIO = 0.50     # Art. 24: grouped / transport / e-commerce packaging
TARGET_EMPTY_SPACE_RATIO = 0.40  # target for mixed orders used in the case study
RECYCLABLE_SCREEN = 0.80         # internal screening threshold, share by weight

# Same rows as table 1 of the submission.
MILESTONES = (
    ('2026-08-12', '製造商須備妥技術文件與符合性聲明', '第 15、39 條'),
    ('2026-08-12', '食品接觸包裝適用 PFAS 限值', '第 5 條'),
    ('2028-08-12', '適用範圍內的包裝採用統一材質標示', '第 12 條'),
    ('2030-01-01', '依可回收設計準則評估包裝等級', '第 6 條'),
    ('2030-01-01', '塑膠包裝須達到再生料最低含量', '第 7 條'),
    ('2030-01-01', '集合、運輸及電商包裝空隙率上限 50%', '第 24 條'),
    ('2030-01-01', '在維持必要功能下減少重量及體積', '第 10 條'),
    ('2038-01-01', '適用包裝須達可回收性能 A 或 B 級', '第 6 條'),
)

# Materials flagged on the scheme page.
WATCH_FAMILIES = {
    'eps': '發泡聚苯乙烯（EPS）',
    'composite': '覆膜複合材質',
}


def screen(share: float) -> str:
    """Screening result for the recyclable share by weight."""
    return '通過' if share >= RECYCLABLE_SCREEN - 1e-9 else '待改善'
