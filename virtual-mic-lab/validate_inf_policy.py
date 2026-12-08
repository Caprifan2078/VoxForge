"""Verify the lab-specific INF default-endpoint policy; not a full INF parser."""
import argparse
import csv
from pathlib import Path

SECTIONS=("voxforgevirtualmiclab.i.topologyspeaker.addreg",
          "voxforgevirtualmiclab.i.topologymicarray1.addreg")
KEY="pkey_audiodevice_neversetasdefaultendpoint"
ASSOC="pkey_audioendpoint_association"

def check(text):
    sections={};current=None
    for raw in text.splitlines():
        # Relevant lab lines have no quoted semicolons. Other INF settings
        # are validated separately by Microsoft's InfVerif/Inf2Cat.
        line=raw.split(";",1)[0].strip()
        if not line:continue
        if line.startswith("[") and line.endswith("]"):
            current=line[1:-1].casefold()
            if current in sections:raise ValueError("Duplicate INF section")
            sections[current]=[]
        elif current is not None:sections[current].append(line)
    strings={}
    for line in sections.get("strings",[]):
        if "=" not in line:continue
        k,v=line.split("=",1);k=k.strip().casefold()
        if k in strings:raise ValueError("Duplicate string key")
        strings[k]=v.strip().strip('"').casefold()
    if strings.get(KEY)!="{f3e80bef-1723-4ff2-bcc4-7f83dc5e46d4},3":
        raise ValueError("Missing or incorrect no-default property")
    if strings.get(ASSOC)!="{1da5d803-d492-4edd-8c23-e0c0ffee7f0e},2" or strings.get("ksnodetype_any")!="{00000000-0000-0000-0000-000000000000}":
        raise ValueError("Invalid endpoint association")
    for section in SECTIONS:
        rows=[tuple(x.strip().casefold() for x in next(csv.reader([line]))) for line in sections.get(section,[])]
        prop=[row for row in rows if len(row)>2 and row[2]==f"%{KEY}%"]
        assoc=[row for row in rows if len(row)>2 and row[2]==f"%{ASSOC}%"]
        if prop!=[("hkr",r"ep\0",f"%{KEY}%","0x00010001","0x00000307")] or assoc!=[("hkr",r"ep\0",f"%{ASSOC}%","","%ksnodetype_any%")]:
            raise ValueError("Incorrect no-default role mask/association in "+section)
    return True

def read_inf(path):
    data=path.read_bytes()
    if len(data)>1024*1024:raise ValueError("INF exceeds limit")
    if data.startswith((b"\xff\xfe",b"\xfe\xff")):return data.decode("utf-16")
    return data.decode("utf-8-sig")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("inf",type=Path);args=p.parse_args()
    check(read_inf(args.inf));print("INF_NO_DEFAULT_POLICY_PASS")
