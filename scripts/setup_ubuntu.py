"""Install packaged backend dependencies without Node.js/npm."""
from pathlib import Path
import os
import subprocess
import sys

root = Path(__file__).resolve().parent.parent
venv = root / '.venv'
python = venv / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
if sys.version_info < (3, 10) or sys.version_info >= (3, 13):
    raise SystemExit('Python 3.10–3.12 が必要です')
if not (root / 'dist' / 'index.html').exists():
    raise SystemExit('配布ZIP内の dist/ がありません')
subprocess.run([sys.executable, '-m', 'venv', str(venv)], check=True)
subprocess.run([str(python), '-m', 'pip', 'install', '-r', str(root / 'requirements.lock.txt')], check=True)
print('準備完了: python3 scripts/start_ubuntu.py')
