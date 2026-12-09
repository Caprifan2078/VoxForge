"""Experimental Helium quality/latency sweep; never changes stock presets."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

STOCK = ('Гелий', 4, 10, 5.5, 0, 0)
# Isolate formant, pitch, and engine changes. No effect or blend change.
VARIANTS = (
    ('stock', 'fast', 10, 5.5),
    ('formant35', 'fast', 10, 3.5),
    ('formant25', 'fast', 10, 2.5),
    ('pitch85', 'fast', 8.5, 5.5),
    ('tracked', 'tracked', 10, 5.5),
    ('ultra', 'ultra', 10, 5.5),
)
START, END, PER_GENDER = 256, 512, 6


def screen(stock_wer, candidate_wer, pitch_checks, complete):
    """Exploratory gate: improvement without losing the high-pitch effect."""
    return bool(complete and len(pitch_checks) == 2 and
                stock_wer - candidate_wer >= .05 - 1e-12 and
                all(p['shift_semitones'] is not None and p['shift_semitones'] >= 7 and
                    p['coverage'] >= .65 * p['stock_coverage'] and p['stock_coverage'] > 0
                    for p in pitch_checks))


def main():
    import numpy as np
    import pyarrow.parquet as pq
    from vosk import Model, SetLogLevel
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / 'desktop-lab'))
    from features import effective_preset, load_clip, RATE
    from native import Engine
    from live import render_clip
    from voice_quality_human import data_file, norm, edit, recognize, REVISION, SHA
    from voice_quality_pitch import pitch
    import wave

    p = argparse.ArgumentParser()
    for key in ('lib', 'asr', 'dataset', 'speech', 'output'):
        p.add_argument('--' + key, required=True, type=Path)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    tree = ast.parse((root / 'desktop-lab/app.py').read_text(encoding='utf-8'))
    catalog = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == 'PRESETS' for t in n.targets))
    if STOCK not in catalog:
        raise ValueError('Stock Helium changed; re-register comparison')
    presets = {label: effective_preset((STOCK[0], STOCK[1], shift, formant, *STOCK[4:]), profile)
               for label, profile, shift, formant in VARIANTS}
    delays = {}
    for label, preset in presets.items():
        with Engine(a.lib, preset[1]) as eng:
            delays[label] = eng.delay_ms
    data_file(a.dataset)
    SetLogLevel(-1)
    model = Model(str(a.asr))
    report = {'scope': 'Exploratory matched Russian speech WER and synthetic pitch checks; not MOS or live latency.',
              'dataset_revision': REVISION, 'dataset_sha256': SHA, 'range': [START, END],
              'native_artifact_run': 48286196647, 'native_sha256': hashlib.sha256(a.lib.read_bytes()).hexdigest(),
              'presets': presets, 'algorithm_delay_ms': delays, 'screened': [], 'rows': [], 'pitch': {}}
    counts = {'0': 0, '1': 0}
    selected = []
    seen_ids, seen_audio = set(), set()
    index = -1
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / 'source.audio'
        for batch in pq.ParquetFile(a.dataset).iter_batches(batch_size=8, columns=['id','audio','transcription','gender']):
            for row in batch.to_pylist():
                index += 1
                if index < START:
                    continue
                if index >= END or min(counts.values()) == PER_GENDER:
                    break
                gender, ident = str(row['gender']), row['id']
                truth, raw = norm(row['transcription']), row['audio']['bytes']
                if gender not in counts or counts[gender] >= PER_GENDER or not 5 <= len(truth) <= 35 or not raw or len(raw)>8_000_000:
                    continue
                digest = hashlib.sha256(raw).hexdigest()
                if ident in seen_ids or digest in seen_audio:
                    continue
                source.write_bytes(raw)
                pcm = subprocess.run(['ffmpeg','-v','error','-i',str(source),'-t','10.02','-ac','1','-ar',str(RATE),'-f','s16le','-'],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout
                if not 3*RATE*2 <= len(pcm) <= 10*RATE*2:
                    continue
                errors = edit(truth, norm(recognize(model, pcm)))
                eligible = errors <= .25*len(truth)
                report['screened'].append({'row':index, 'id':ident, 'gender':gender, 'baseline_errors':errors, 'words':len(truth), 'eligible':eligible})
                if not eligible:
                    continue
                seen_ids.add(ident); seen_audio.add(digest); counts[gender] += 1
                selected.append((index, ident, gender, truth, pcm, digest))
            if index >= END or min(counts.values()) == PER_GENDER:
                break
    report['counts'] = counts
    report['complete'] = min(counts.values()) == PER_GENDER
    if not report['complete']:
        (a.output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        raise SystemExit('Insufficient balanced speech')
    labels = list(presets)
    for index, ident, gender, truth, pcm, digest in selected:
        rec = {'row':index, 'id':ident, 'gender':gender, 'words':len(truth), 'source_sha256':digest, 'conditions':{}}
        offset = len(report['rows']) % len(labels)
        for label in labels[offset:] + labels[:offset]:
            start = time.perf_counter()
            out = render_clip(a.lib, pcm, presets[label], gain=.5)
            elapsed = time.perf_counter()-start
            if len(out) != len(pcm):
                raise ValueError('Duration drift')
            signal = np.frombuffer(out,dtype='<i2').astype(np.float64)
            if not 1 <= np.sqrt(np.mean(signal*signal)) <= np.max(np.abs(signal)) <= 16384:
                raise ValueError('Invalid rendered PCM')
            rec['conditions'][label] = {'word_errors':edit(truth,norm(recognize(model,out))),
                                         'offline_rtf':elapsed/(len(pcm)/2/RATE)}
        report['rows'].append(rec)
        print('HELIUM_QA_ROW',index,gender,len(truth),flush=True)
    for filename in ('test-voice.wav','test-voice-female.wav'):
        pcm = load_clip(a.speech/filename)
        ts, base = pitch(pcm)
        voiced = base > 0
        if not voiced.any():
            raise ValueError('No source pitch')
        checks = {}
        folder = a.output/Path(filename).stem
        folder.mkdir()
        for label, preset in presets.items():
            out = render_clip(a.lib,pcm,preset,gain=.5)
            times, f = pitch(out)
            if times.shape != ts.shape or not np.allclose(times,ts,rtol=0,atol=1e-8):
                raise ValueError('Pitch time mismatch')
            common = voiced & (f > 0)
            checks[label] = {'coverage':float(common.sum()/voiced.sum()),
                             'shift_semitones':float(np.median(12*np.log2(f[common]/base[common]))) if common.any() else None}
            with wave.open(str(folder/(label+'.wav')),'wb') as wav:
                wav.setparams((1,2,RATE,0,'NONE',''));wav.writeframes(out)
        for check in checks.values():
            check['stock_coverage'] = checks['stock']['coverage']
        report['pitch'][filename] = checks
    words = sum(r['words'] for r in report['rows'])
    stock_errors = sum(r['conditions']['stock']['word_errors'] for r in report['rows'])
    report['aggregate'] = []
    for label in labels:
        items = [r['conditions'][label] for r in report['rows']]
        errors = sum(i['word_errors'] for i in items)
        candidate_wer = errors/words
        entry = {'variant':label, 'words':words, 'errors':errors, 'wer':candidate_wer,
                 'offline_rtf_p95':float(np.percentile([i['offline_rtf'] for i in items],95)),
                 'algorithm_delay_ms':delays[label],
                 'screen_pass':label!='stock' and screen(stock_errors/words,candidate_wer,[v[label] for v in report['pitch'].values()],report['complete'])}
        report['aggregate'].append(entry)
    (a.output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print('HELIUM_QA',json.dumps({'counts':counts,'aggregate':report['aggregate'],'pitch':report['pitch']},ensure_ascii=False),flush=True)


if __name__ == '__main__':
    main()
