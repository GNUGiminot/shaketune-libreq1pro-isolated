#!/usr/bin/env python3
"""Build the offline source package without venv, device files or private results."""
import gzip,hashlib,io,tarfile
from pathlib import Path
from verify_offline import verify
root=Path(__file__).resolve().parent
verify(root)
version='ShakeTune-LibreQ1-0.3.0'
files=[]
for folder in ['shaketune','tests','fixtures','offline','docs']:
    files.extend(p for p in (root/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
files.extend(root/name for name in ['README.md','README.en.md','STRUCTURE.md','CHANGELOG.md','LICENSE','requirements-frozen.txt','install.sh','activate.sh','start.sh','stop.sh','isolated_worker.py','verify_offline.py','prepare_validation.py','build_offline.py','shaketune-isolated.cfg','upstream-version.json','upstream.tar.gz','isolation.patch'])
files=sorted(set(files),key=lambda p:p.relative_to(root).as_posix())
manifest=''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(root).as_posix()+'\n' for p in files).encode()
out=root/'artifacts'/ (version+'-offline.tar.gz');out.parent.mkdir(exist_ok=True)
with out.open('wb') as raw:
    with gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0) as compressed:
        with tarfile.open(fileobj=compressed,mode='w') as archive:
            for p in files:
                data=p.read_bytes();info=tarfile.TarInfo(version+'/'+p.relative_to(root).as_posix());info.size=len(data);info.mode=0o755 if p.suffix=='.sh' else 0o644
                archive.addfile(info,io.BytesIO(data))
            info=tarfile.TarInfo(version+'/PACKAGE_SHA256SUMS');info.size=len(manifest);info.mode=0o644;archive.addfile(info,io.BytesIO(manifest))
digest=hashlib.sha256(out.read_bytes()).hexdigest();out.with_suffix(out.suffix+'.sha256').write_text(digest+'  '+out.name+'\n',encoding='utf-8')
print(out);print('Files:',len(files)+1,'SHA256:',digest)
