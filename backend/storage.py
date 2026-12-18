import json
import os
from pathlib import Path
from uuid import UUID,uuid4

class Storage:
    def __init__(self,path): self.path=Path(path)
    def save(self,project):
        self.path.mkdir(parents=True,exist_ok=True)
        key=str(uuid4()); dest=self.path/f'{key}.json'; temp=dest.with_suffix('.tmp')
        temp.write_text(json.dumps(project,ensure_ascii=False),encoding='utf-8'); os.replace(temp,dest)
        return key
    def load(self,key): return json.loads((self.path/f'{UUID(key)}.json').read_text(encoding='utf-8'))
    def list(self):
        return [{'id':p.stem,'name':json.loads(p.read_text(encoding='utf-8'))['name']} for p in sorted(self.path.glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True)]
