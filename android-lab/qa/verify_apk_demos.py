"""Verify the exact packaged demo set, not just its count."""
import argparse
import zipfile
import wave
import io
from voice_catalog_fixture import voices

def main():
    p=argparse.ArgumentParser();p.add_argument("apk");a=p.parse_args()
    expected={"assets/voices/"+v[0]+".wav" for v in voices()}
    with zipfile.ZipFile(a.apk) as z:
        entries=[i for i in z.infolist() if i.filename.startswith("assets/voices/") and i.filename.endswith(".wav")]
        actual={i.filename for i in entries}
        if actual!=expected or len(entries)!=len(expected):
            raise ValueError(f"Missing={sorted(expected-actual)}, unexpected={sorted(actual-expected)}, duplicate={len(entries)-len(actual)}")
        for entry in entries:
            if entry.compress_type!=zipfile.ZIP_STORED:raise ValueError("Compressed demo: "+entry.filename)
            with wave.open(io.BytesIO(z.read(entry)),"rb") as w:
                if (w.getframerate(),w.getnchannels(),w.getsampwidth())!=(48000,1,2) or w.getnframes()<48000:
                    raise ValueError("Invalid demo: "+entry.filename)
    print(f"{len(entries)} exact, uncompressed PCM demo WAVs verified")
if __name__=="__main__":main()
