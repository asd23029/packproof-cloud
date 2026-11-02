"""Offline deployment preflight: no network calls, no secrets printed."""
from pathlib import Path
import importlib.util
import os
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]

def check():
    failures=[]
    for mod in ('streamlit','pymupdf','pandas','openpyxl','docx','PIL','numpy','requests'):
        ok=importlib.util.find_spec(mod) is not None
        print(('OK' if ok else 'FAIL'), 'Python:', mod)
        if not ok: failures.append(mod)
    exe=shutil.which('tesseract')
    if exe:
        try:
            cp=subprocess.run([exe,'--list-langs'],text=True,capture_output=True,timeout=15)
            langs=set((cp.stdout+'\n'+cp.stderr).splitlines())
            ok=cp.returncode==0 and {'eng','chi_tra'}.issubset(langs)
        except (OSError,subprocess.TimeoutExpired): ok=False
    else: ok=False
    print(('OK' if ok else 'FAIL'),'OCR: Tesseract eng + chi_tra')
    if not ok: failures.append('OCR')
    for name in ('SUPABASE_URL','SUPABASE_ANON_KEY','OPENAI_API_KEY'):
        # Required only for the deployed app; never print values.
        print(('SET' if os.environ.get(name) else 'NOT SET'), 'Environment:', name)
    print(('PASS' if not failures else 'INCOMPLETE'), 'Local checks')
    return 0 if not failures else 1

if __name__=='__main__': sys.exit(check())
