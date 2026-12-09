"""Explicit first-time model installation; no code execution from model repository."""
import hashlib
import json
from pathlib import Path
import urllib.request
import re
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

def check(cancel):
    if cancel():raise InterruptedError("Загрузка моделей отменена")

def read_limited(stream,limit,cancel):
    result=bytearray()
    while len(result)<=limit:
        check(cancel)
        chunk=stream.read(min(65536,limit+1-len(result)))
        if not chunk:break
        result.extend(chunk)
    check(cancel)
    if len(result)>limit:raise RuntimeError("Oversized metadata")
    return bytes(result)

def hash_file(path,digest,cancel,progress):
    if not path.is_file():return False
    size=path.stat().st_size
    if not 0<size<100_000_000:return False
    h=hashlib.sha256();n=0
    with path.open("rb") as src:
        while True:
            check(cancel)
            chunk=src.read(1024*1024)
            if not chunk:break
            n+=len(chunk)
            if n>size:return False
            h.update(chunk);progress({"phase":"model_verify","file":path.name,"done":n,"total":size})
    check(cancel)
    return n==size and h.hexdigest()==digest

def local_verified(dest,cancel,progress):
    # A cached installation still checks every model against the immutable
    # published hash. Never trust a marker or mtime alone.
    try:
        with (dest/"provenance.json").open("rb") as src:
            meta=json.loads(read_limited(src,65536,cancel))
        if not isinstance(meta,dict) or meta.get("repository")!=REPO or meta.get("files")!=FILES:return False
        rev=meta.get("revision")
        if not isinstance(rev,str) or not re.fullmatch(r"[a-f0-9]{40,64}",rev):return False
        with (dest/"LICENSE.txt").open("rb") as src:validate_license(read_limited(src,65536,cancel))
    except InterruptedError:raise
    except (OSError,ValueError,RuntimeError):return False
    return all(hash_file(dest/Path(name).name,digest,cancel,progress) for name,digest in FILES.items())

def write_atomic(path,data,cancel):
    # Publish complete metadata only; keep the previous file on write failure.
    check(cancel)
    fd,tmp=tempfile.mkstemp(dir=path.parent,suffix=".part")
    try:
        with os.fdopen(fd,"wb") as out:
            out.write(data);out.flush();os.fsync(out.fileno())
        check(cancel)
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)

def install(dest,*,cancel=lambda:False,progress=lambda _:None):
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    check(cancel)
    if local_verified(dest,cancel,progress):
        check(cancel)
        progress({"phase":"model_ready","offline":True});return {"offline":True}
    progress({"phase":"model_metadata"})
    with urllib.request.urlopen("https://huggingface.co/api/models/"+REPO+"?blobs=true",timeout=30) as response:
        meta=json.loads(read_limited(response,2*1024*1024,cancel))
    if not isinstance(meta,dict) or meta.get("id")!=REPO:raise RuntimeError("Unexpected repository")
    revision=meta["sha"]
    if not isinstance(revision,str) or not re.fullmatch(r"[a-f0-9]{40,64}",revision):raise RuntimeError("Invalid model revision")
    siblings={f["rfilename"]:f for f in meta["siblings"]}
    planned=[]
    for name,prefix in FILES.items():
        f=siblings[name];digest=f.get("lfs",{}).get("sha256","")
        if len(digest)!=64 or digest!=prefix:raise RuntimeError("Published model revision changed: "+name)
        size=f.get("size") or f.get("lfs",{}).get("size")
        if not isinstance(size,int) or not 0<size<100_000_000:raise RuntimeError("Unexpected model size")
        planned.append((name,digest,size))
    # Validate the entire manifest before replacing any model.
    for name,digest,size in planned:
        target=dest/Path(name).name
        if target.is_file() and target.stat().st_size==size and hash_file(target,digest,cancel,progress):continue
        check(cancel)
        fd,tmp=tempfile.mkstemp(dir=dest,suffix=".part");os.close(fd)
        try:
            h=hashlib.sha256();n=0
            progress({"phase":"model_download","file":target.name,"done":0,"total":size})
            with urllib.request.urlopen(f"https://huggingface.co/{REPO}/resolve/{revision}/{name}",timeout=30) as src,open(tmp,"wb") as out:
                reader=getattr(src,"read1",src.read)
                while True:
                    check(cancel)
                    chunk=reader(65536)
                    if not chunk:break
                    n+=len(chunk)
                    if n>size:raise RuntimeError("Oversized download")
                    h.update(chunk);out.write(chunk)
                    progress({"phase":"model_download","file":target.name,"done":n,"total":size})
            check(cancel)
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
            model_card=read_limited(src,131072,cancel)
        if len(model_card)>131072:raise RuntimeError("Model card too large")
        if card.get("license")!="mit" and b"MIT License" not in model_card:
            raise RuntimeError("Model license not confirmed")
        write_atomic(dest/"MODEL_CARD.md",model_card,cancel)
        license_url="https://raw.githubusercontent.com/myshell-ai/OpenVoice/main/LICENSE"
    with urllib.request.urlopen(license_url,timeout=30) as src:
        notice=read_limited(src,65536,cancel)
    check(cancel)
    validate_license(notice)
    write_atomic(dest/"LICENSE.txt",notice,cancel)
    write_atomic(dest/"provenance.json",json.dumps({"repository":REPO,"revision":revision,"license_url":license_url,"files":FILES},indent=2).encode("utf-8"),cancel)
    progress({"phase":"model_ready","offline":False});return {"offline":False}
if __name__=="__main__":install(sys.argv[1] if len(sys.argv)>1 else "models/openvoice")
