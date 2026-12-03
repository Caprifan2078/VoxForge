"""Explicit first-time model installation; no code execution from model repository."""
import hashlib
import json
from pathlib import Path
import urllib.request
import shutil
import sys
import tempfile
import os

REPO="moonbox-dev/OpenVoiceV2-ONNX"
FILES={"int8/ref_encoder.onnx":"2e8b8b34c880b6f5759b31e7a8ee4ac0a5eeeca2362ec5d1270c10793703ad02","int8/converter.onnx":"17c254cb33ca437f192d80e3bdc9cfdde39620aeb995a472345352e393955b64"}
def validate_license(notice):
    # The upstream MyShell license has no 'MIT License' heading.
    # Require the actual grant, retention condition and disclaimer.
    if not isinstance(notice,bytes) or not 0<len(notice)<=65536:
        raise RuntimeError("Unexpected model license size")
    normalized=b" ".join(notice.lower().split())
    required=(b"copyright",b"permission is hereby granted",b"without restriction",
              b"copyright notice and this permission notice",b"without warranty",
              b"in no event shall the authors or copyright holders be liable")
    if not all(token in normalized for token in required):
        raise RuntimeError("Unexpected model license text")

def install(dest):
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    with urllib.request.urlopen("https://huggingface.co/api/models/"+REPO+"?blobs=true",timeout=60) as response:
        meta=json.load(response)
    if meta.get("id")!=REPO:raise RuntimeError("Unexpected repository")
    revision=meta["sha"]
    siblings={f["rfilename"]:f for f in meta["siblings"]}
    for name,prefix in FILES.items():
        f=siblings[name];digest=f.get("lfs",{}).get("sha256","")
        if len(digest)!=64 or digest!=prefix:raise RuntimeError("Published model revision changed: "+name)
        size=f.get("size") or f.get("lfs",{}).get("size")
        if not isinstance(size,int) or not 0<size<100_000_000:raise RuntimeError("Unexpected model size")
        target=dest/Path(name).name
        if target.is_file() and target.stat().st_size==size and hashlib.sha256(target.read_bytes()).hexdigest()==digest:continue
        fd,tmp=tempfile.mkstemp(dir=dest,suffix=".part");os.close(fd)
        try:
            h=hashlib.sha256();n=0
            with urllib.request.urlopen(f"https://huggingface.co/{REPO}/resolve/{revision}/{name}",timeout=120) as src,open(tmp,"wb") as out:
                while chunk:=src.read(1024*1024):
                    n+=len(chunk)
                    if n>size:raise RuntimeError("Oversized download")
                    h.update(chunk);out.write(chunk)
            if n!=size or h.hexdigest()!=digest:raise RuntimeError("Download integrity failed")
            os.replace(tmp,target)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
        print(target.name,size,digest,flush=True)
    licenses=[k for k in siblings if k.lower() in ("license","license.txt","license.md")]
    # The export repository has no separate LICENSE in its file tree.
    # Require MIT metadata/card before falling back to the original upstream notice.
    if licenses:
        license_url=f"https://huggingface.co/{REPO}/resolve/{revision}/{licenses[0]}"
    else:
        card=meta.get("cardData") or {}
        with urllib.request.urlopen(f"https://huggingface.co/{REPO}/resolve/{revision}/README.md",timeout=30) as src:
            model_card=src.read(131073)
        if len(model_card)>131072:raise RuntimeError("Model card too large")
        if card.get("license")!="mit" and b"MIT License" not in model_card:
            raise RuntimeError("Model license not confirmed")
        (dest/"MODEL_CARD.md").write_bytes(model_card)
        license_url="https://raw.githubusercontent.com/myshell-ai/OpenVoice/main/LICENSE"
    with urllib.request.urlopen(license_url,timeout=30) as src:
        notice=src.read(65537)
    validate_license(notice)
    (dest/"LICENSE.txt").write_bytes(notice)
    (dest/"provenance.json").write_text(json.dumps({"repository":REPO,"revision":revision,"license_url":license_url,"files":{k:siblings[k].get("lfs",{}).get("sha256") for k in FILES}},indent=2))
if __name__=="__main__":install(sys.argv[1] if len(sys.argv)>1 else "models/openvoice")
