"""Cross-platform local setup/start/test helper (Python 3.11+)."""
import os
from pathlib import Path
import subprocess
import sys
ROOT=Path(__file__).resolve().parent.parent
os.chdir(ROOT)
python=ROOT/'.venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
npm='npm.cmd' if os.name=='nt' else 'npm'
def run(*args): subprocess.run([str(a) for a in args],check=True)
action=sys.argv[1] if len(sys.argv)>1 else 'help'
if action=='setup':
    run(sys.executable,'-m','venv','.venv')
    run(python,'-m','pip','install','-r','requirements.lock.txt')
    run(npm,'ci');run(npm,'run','build')
elif action=='start': run(python,'-m','uvicorn','backend.app:app','--host','127.0.0.1','--port','8000')
elif action=='test':
    run(python,'-m','pytest','-q');run(npm,'test');run(npm,'run','build')
else: print('python scripts/manage.py [setup|start|test]')
