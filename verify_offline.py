#!/usr/bin/env python3
"""Verify shipped wheels without importing or installing any dependencies."""
import hashlib
from pathlib import Path

def verify(root):
    folder = Path(root) / 'offline'
    checked = 0
    for line in (folder / 'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        expected, relative = line.split(None, 1)
        path = (folder / relative.strip()).resolve()
        if not path.is_relative_to(folder.resolve()):
            raise ValueError('Invalid wheel path')
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != expected:
            raise ValueError('Offline dependency checksum mismatch: ' + relative)
        checked += 1
    if not checked:
        raise ValueError('No offline dependencies listed')
    return checked

if __name__ == '__main__':
    print('Verified offline wheels:', verify(Path(__file__).resolve().parent))
