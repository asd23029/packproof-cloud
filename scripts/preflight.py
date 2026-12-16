"""Offline deployment preflight: no network calls, no secrets printed."""
from pathlib import Path
import importlib.util
import os
import sys

ROOT = Path(__file__).resolve().parents[1]


def check() -> int:
    failures = []
    for mod in ('streamlit', 'pandas', 'openpyxl', 'plotly', 'requests'):
        ok = importlib.util.find_spec(mod) is not None
        print(('OK' if ok else 'FAIL'), 'Python:', mod)
        if not ok:
            failures.append(mod)
    for name in ('SUPABASE_URL', 'SUPABASE_ANON_KEY'):
        # Optional: guest mode works without cloud settings. Never print values.
        print(('SET' if os.environ.get(name) else 'NOT SET (guest mode only)'), 'Environment:', name)
    print(('PASS' if not failures else 'INCOMPLETE'), 'Local checks')
    return 0 if not failures else 1


if __name__ == '__main__':
    sys.exit(check())
