"""Local named reference presets. No recordings copied, no permission stored."""
import hashlib
import json
import os
from pathlib import Path
import tempfile

LIMIT=64
MAX_FILE=8*1024*1024
MAX_JSON=256*1024

def bank_path():
    return Path(os.environ.get("LOCALAPPDATA",Path.home()/".local"/"share"))/"VoxForge"/"voice-bank.json"

def digest(path):
    path=Path(path)
    if not path.is_file() or path.suffix.lower()!=".wav" or not 1<=path.stat().st_size<=MAX_FILE:
        raise ValueError("Нужен существующий WAV до 8 МиБ")
    h=hashlib.sha256()
    total=0
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(65536),b""):
            total+=len(chunk)
            if total>MAX_FILE:raise ValueError("Слишком большой WAV")
            h.update(chunk)
    return h.hexdigest()

def validate(rows):
    if not isinstance(rows,list) or len(rows)>LIMIT:raise ValueError("Неверный банк голосов")
    seen=set()
    for r in rows:
        if not isinstance(r,dict) or set(r)!={"name","path","sha256","strength"}:raise ValueError("Неверный голосовой профиль")
        n,p,h,s=r["name"],r["path"],r["sha256"],r["strength"]
        if not isinstance(n,str) or not 1<=len(n.strip())<=60 or n!=n.strip() or any(ord(c)<32 for c in n) or n.casefold() in seen:raise ValueError("Неверное или повторяющееся имя")
        if not isinstance(p,str) or not 1<=len(p)<=2048 or not Path(p).is_absolute() or any(ord(c)<32 for c in p):raise ValueError("Неверный путь WAV")
        if not isinstance(h,str) or len(h)!=64 or any(c not in "0123456789abcdef" for c in h):raise ValueError("Неверная контрольная сумма")
        if type(s)!=int or not 0<=s<=100:raise ValueError("Неверная сила тембра")
        seen.add(n.casefold())
    return rows

def load(path):
    path=Path(path)
    if not path.exists():return []
    if path.stat().st_size>MAX_JSON:raise ValueError("Банк слишком большой")
    return validate(json.loads(path.read_text(encoding="utf-8")))

def save(path,rows):
    data=json.dumps(validate(rows),ensure_ascii=False,indent=2).encode("utf-8")
    if len(data)>MAX_JSON:raise ValueError("Банк слишком большой")
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".bank-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:f.write(data)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def add(path,name,reference,strength):
    reference=Path(reference).resolve(strict=True)
    row={"name":name.strip(),"path":str(reference),"sha256":digest(reference),"strength":strength}
    rows=load(path)
    # No silent overwrite, even with a case-only name change.
    save(path,[*rows,row])
    return row

def select(row):
    validate([row])
    p=Path(row["path"])
    if digest(p)!=row["sha256"]:raise ValueError("Файл образца изменился. Добавьте его заново.")
    return p,row["strength"]

def remove(path,name):
    rows=load(path)
    result=[r for r in rows if r["name"]!=name]
    if len(result)==len(rows):raise ValueError("Профиль не найден")
    save(path,result)

def find(rows,query):
    """Match all words case-insensitively against profile names."""
    validate(rows)
    terms=str(query).casefold().split()
    return [r for r in rows if all(t in r["name"].casefold() for t in terms)]

def add_many(path,references,strength=80):
    """One bounded batch, one atomic save. Invalid/duplicate files are reported."""
    from reference_quality import inspect_reference
    if not isinstance(references,(list,tuple)) or not 1<=len(references)<=12:
        raise ValueError("Выберите от 1 до 12 WAV за раз")
    if type(strength)!=int or not 0<=strength<=100:raise ValueError("Неверная сила тембра")
    rows=load(path)
    names={r["name"].casefold() for r in rows}
    hashes={r["sha256"] for r in rows}
    added=[];skipped=[]
    for item in references:
        label=Path(item).name
        try:
            if len(rows)+len(added)>=LIMIT:raise ValueError("Банк заполнен (64 профиля)")
            ref=Path(item).resolve(strict=True)
            h=digest(ref)
            if h in hashes:raise ValueError("Такой образец уже есть")
            quality=inspect_reference(ref)
            if any(k in quality["warnings"] for k in ("very_quiet","stereo_cancellation","mostly_quiet")):
                raise ValueError("Слишком тихий или некорректный образец")
            if digest(ref)!=h:raise ValueError("Файл изменился при проверке")
            name=ref.stem.strip()[:60].strip()
            row={"name":name,"path":str(ref),"sha256":h,"strength":strength}
            validate([row])
            if name.casefold() in names:raise ValueError("Профиль с таким именем уже есть")
            added.append(row);names.add(name.casefold());hashes.add(h)
        except (OSError,ValueError,EOFError) as e:
            skipped.append({"file":label,"reason":str(e)})
        except Exception as e:
            # wave.Error on malformed WAV; propagate unexpected programming errors.
            import wave
            if not isinstance(e,wave.Error):raise
            skipped.append({"file":label,"reason":"Некорректный WAV"})
    if added:save(path,rows+added)
    return {"added":added,"skipped":skipped}

def update_profile(path,old_name,name,strength):
    """Edit metadata atomically, retaining exact WAV identity."""
    rows=load(path)
    for i,r in enumerate(rows):
        if r["name"]==old_name:
            updated={**r,"name":name.strip(),"strength":strength}
            rows[i]=updated
            save(path,rows)
            return updated
    raise ValueError("Профиль не найден")

def relink(path,name,reference):
    """Repair a moved reference only if its exact original bytes match."""
    rows=load(path)
    for i,r in enumerate(rows):
        if r["name"]==name:
            ref=Path(reference).resolve(strict=True)
            if digest(ref)!=r["sha256"]:raise ValueError("Это другой WAV. Добавьте его как отдельный профиль.")
            updated={**r,"path":str(ref)}
            rows[i]=updated
            save(path,rows)
            return updated
    raise ValueError("Профиль не найден")
