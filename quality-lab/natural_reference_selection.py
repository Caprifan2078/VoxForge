"""Deterministic narrator confirmation pool; disjoint from evaluated rows."""
import hashlib

START, END = 0, 640
PER_GENDER = 12
# Exact source row indices from the completed pilot and incomplete extension.
PRIOR_ROWS = frozenset((642, 643, 661, 669, 671, 673, 768, 774))


def raw_rows(path):
    import pyarrow.parquet as pq
    index = -1
    for batch in pq.ParquetFile(path).iter_batches(
            batch_size=8, columns=['id', 'audio', 'transcription', 'gender']):
        for row in batch.to_pylist():
            index += 1
            raw = row['audio']['bytes']
            expected = row['transcription'].strip()
            if raw and len(raw) <= 8_000_000 and 5 <= len(expected.split()) <= 35:
                yield index, row, expected, raw


def confirmation_rows(rows_factory, prior_rows=PRIOR_ROWS):
    """Use two passes of the same pinned corpus; skip repeated IDs/audio.

    Earlier rows may have been used for other voice experiments. This is
    narrator-pilot-disjoint, not corpus-wide or speaker-disjoint validation.
    """
    blocked_ids = set()
    blocked_audio = set()
    found = set()
    for index, row, _, raw in rows_factory():
        if index in prior_rows:
            found.add(index)
            blocked_ids.add(row['id'])
            blocked_audio.add(hashlib.sha256(raw).digest())
    if found != set(prior_rows):
        raise ValueError('Prior narrator evaluation rows missing')
    seen_ids = set(blocked_ids)
    seen_audio = set(blocked_audio)
    for index, row, expected, raw in rows_factory():
        if not START <= index < END:
            continue
        ident = row['id']
        digest = hashlib.sha256(raw).digest()
        if ident in seen_ids or digest in seen_audio:
            continue
        seen_ids.add(ident)
        seen_audio.add(digest)
        yield index, row, expected, raw
