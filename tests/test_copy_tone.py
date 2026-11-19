"""Keep PackProof UI and exported documents free of repetitive disclaimer copy.

The legal status engine, verification gates, and unsigned-document protections
are separately covered by functional tests.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRODUCTION = [ROOT / "app.py"]
PRODUCTION += list((ROOT / "packproof").glob("*.py"))
PRODUCTION += list((ROOT / "pages").glob("*.py"))
UNWANTED = ("不能取代", "不能當作", "不能替代", "仍需")


def test_user_facing_copy_uses_actionable_status_language():
    found = []
    for path in PRODUCTION:
        text = path.read_text(encoding="utf-8")
        for phrase in UNWANTED:
            if phrase in text:
                found.append(f"{path.relative_to(ROOT)}: {phrase}")
    assert not found, "改為資料狀態、證據缺口與具體下一步：" + ", ".join(found)
