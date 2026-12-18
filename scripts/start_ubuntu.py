"""Start the built app on localhost only, without Node.js/npm."""
from pathlib import Path
import os
import subprocess

root = Path(__file__).resolve().parent.parent
python = root / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
if not python.exists():
    raise SystemExit('先に python3 scripts/setup_ubuntu.py を実行してください')
if not (root / 'dist' / 'index.html').exists():
    raise SystemExit('dist/index.html がありません')
subprocess.run([str(python), '-m', 'uvicorn', 'backend.app:app', '--host', '127.0.0.1', '--port', '8000'], cwd=root, check=True)
