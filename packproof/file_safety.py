"""One-way filename normalization for user-controlled supplier SKUs and upload names."""
from __future__ import annotations
import re
import unicodedata
from pathlib import Path

_INVALID = re.compile(r'[/\\\x00-\x1f\x7f<>:"|?*]')
_BAD_WINDOWS = {'CON','PRN','AUX','NUL'} | {f'COM{n}' for n in range(1,10)} | {f'LPT{n}' for n in range(1,10)}


def safe_download_stem(value: object, default: str = 'item') -> str:
    """Return a readable cross-platform ZIP member/file stem, with no separators."""
    value = unicodedata.normalize('NFKC', str(value or ''))
    value = _INVALID.sub('_', value)
    value = value.replace('..','_')
    value = re.sub(r'\s+', '_', value)
    value = re.sub(r'_+', '_', value).strip(' ._')[:72].rstrip(' ._')
    if not value or value.upper().split('.')[0] in _BAD_WINDOWS:
        return default
    return value


def safe_download_filename(value: object, default: str='document') -> str:
    """Drop both POSIX and Windows path prefixes, preserving a safe extension."""
    raw = str(value or '').replace('\\','/').split('/')[-1]
    suffix = Path(raw).suffix.lower()
    if not re.fullmatch(r'\.[a-z0-9]{1,8}',suffix):
        suffix = ''
    stem = raw[:-len(suffix)] if suffix else raw
    return safe_download_stem(stem,default)+suffix
