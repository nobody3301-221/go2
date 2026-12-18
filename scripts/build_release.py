"""Create a source-plus-built-frontend Ubuntu ZIP with no secrets or node_modules."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent.parent
if not (root / 'dist' / 'index.html').is_file():
    raise SystemExit('先に npm run build を実行してください')
files = [root / name for name in ('README.md','ARCHITECTURE.md','REQUIREMENTS.md','ROADMAP.md','AGENTS.md','SDK_MAPPING.md','UBUNTU_TRANSFER.md','VALIDATION_SSH.md','PHASE4D_ADMIN_CHECKLIST.md','PHASE4D_HANDOFF.md','PHASE4E_VALIDATION.md','PHASE4F_LOCAL_SDK.md','PHASE4G_FREE_WALK.md','PHASE4H.md','GESTURE_BLOCKS.md','STANDING_START_IMPROVEMENTS.md','MODE_DIAGNOSTIC_ACCEPTANCE.md','LOCAL_PYTHON_EXIT_FIX.md','SCHOOL_PC_1002_UPDATE.md','SCHOOL_PC_REAL_START.txt','REAL_ROBOT_RUN.md','requirements.lock.txt','go2_runtime.py','package.json','package-lock.json','tsconfig.json','tsconfig.node.json','vite.config.ts','playwright.config.ts','index.html') if (root / name).is_file()]
for folder in ('backend','orin','scripts','dist','src','tests'):
    files.extend(path for path in (root / folder).rglob('*') if path.is_file() and '__pycache__' not in path.parts and path.suffix not in ('.pyc','.swp') and 'test-results' not in path.parts)
output = root / 'release' / 'go2-block-studio-ubuntu22-local-sdk-phase4h-r6.zip'
output.parent.mkdir(exist_ok=True)
with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
    for path in files:
        archive.write(path, path.relative_to(root))
print(output)
