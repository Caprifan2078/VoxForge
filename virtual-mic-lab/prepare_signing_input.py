"""Create a bounded, reproducible unsigned submission INPUT, not an installer."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile

NAMES = ("VoxForgeVirtualMicLab.sys", "VoxForgeVirtualMicLab.inf", "VoxForgeVirtualMicLab.cat")
LIMIT = 16 * 1024 * 1024
NOTICE = b"UNSIGNED RESEARCH BUILD. NOT FOR INSTALLATION.\nNo runtime or kernel safety certification. Requires review, appropriate Microsoft signing and isolated Windows testing.\n"

def read_bounded(p, limit=LIMIT):
    if p.is_symlink() or not p.is_file():
        raise ValueError("Not a regular input file")
    with p.open("rb") as f:
        data = f.read(limit+1)
    if not data or len(data)>limit:
        raise ValueError("Invalid input file size")
    return data

def digest(data):
    return hashlib.sha256(data).hexdigest()

def prepare(stage, report, license_path, source, output):
    if not re.fullmatch(r"[a-f0-9]{40}", source):
        raise ValueError("Invalid source revision")
    if output.exists():
        raise ValueError("Output already exists")
    expected = {name.casefold():name for name in NAMES}
    files = list(stage.iterdir())
    if len(files)!=len(expected) or {p.name.casefold() for p in files}!=set(expected):
        raise ValueError("Unexpected package contents")
    records=json.loads(read_bounded(report,65536).decode("utf-8-sig"))
    if not isinstance(records,list) or len(records)!=len(expected):
        raise ValueError("Invalid manifest count")
    manifest={}
    for rec in records:
        if not isinstance(rec,dict) or set(rec)!={"name","bytes","sha256"}:
            raise ValueError("Invalid manifest record")
        name=rec["name"]
        if not isinstance(name,str) or name.casefold() not in expected or name.casefold() in manifest:
            raise ValueError("Invalid manifest filename")
        size,sha=rec["bytes"],rec["sha256"]
        if type(size) is not int or not 1<=size<=LIMIT or not isinstance(sha,str) or not re.fullmatch(r"[0-9a-fA-F]{64}",sha):
            raise ValueError("Invalid size or digest")
        manifest[name.casefold()]=(size,sha.lower())
    payload={}
    for path in files:
        key=path.name.casefold()
        data=read_bounded(path)
        if (len(data),digest(data))!=manifest[key]:
            raise ValueError("Package hash mismatch: "+expected[key])
        payload[expected[key]]=data
    payload["LICENSE-Microsoft.txt"]=read_bounded(license_path,65536)
    payload["READ_ME_UNSIGNED.txt"]=NOTICE
    metadata={"schema":1,"source":source,"status":"UNSIGNED_NOT_INSTALLED",
              "files":[{"name":n,"bytes":len(payload[n]),"sha256":digest(payload[n])} for n in sorted(payload)]}
    payload["manifest.json"]=(json.dumps(metadata,sort_keys=True,indent=2)+"\n").encode()
    # No absolute paths, arbitrary members, or timestamp-dependent archive metadata.
    created=False
    try:
        with zipfile.ZipFile(output,"x",compression=zipfile.ZIP_DEFLATED) as z:
            created=True
            for name in sorted(payload):
                info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0))
                info.compress_type=zipfile.ZIP_DEFLATED
                info.external_attr=0o100644<<16
                z.writestr(info,payload[name])
        with zipfile.ZipFile(output) as z:
            if z.namelist()!=sorted(payload) or any(z.read(n)!=payload[n] for n in payload):
                raise ValueError("Archive readback mismatch")
    except Exception:
        if created:output.unlink(missing_ok=True)
        raise
    return digest(read_bounded(output,4*LIMIT))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",type=Path);p.add_argument("report",type=Path)
    p.add_argument("license",type=Path);p.add_argument("source");p.add_argument("output",type=Path)
    a=p.parse_args()
    print("UNSIGNED_SUBMISSION_INPUT_SHA256",prepare(a.stage,a.report,a.license,a.source,a.output))
if __name__=="__main__":main()
