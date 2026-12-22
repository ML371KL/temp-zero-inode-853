"""Код правил и модели — ровно те, под которые заморожены числа в rules.json (отпечаток freeze.py)."""
import hashlib, json, sys
from pathlib import Path
E = Path(__file__).resolve().parents[1] / 'engine'; h = hashlib.sha256()
for p in sorted(E.glob('*.py')) + sorted((E / 'models').glob('*')):
    if p.name not in ('build.py', 'diary.py', 'collect.py', 'yahoo.py'):
        h.update(p.name.encode() + p.read_bytes())
w = json.loads((E / 'rules.json').read_text())['code_sha256']; print('отпечаток', h.hexdigest()[:12], 'в rules.json', w[:12]); sys.exit(h.hexdigest() != w)
