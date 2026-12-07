"""Conservative label-based classification for the experimental VoxForge pair.

Names are hints, not Windows PnP identity or evidence of driver signing.
No device activation or default-device changes here.
"""
import re

LAB = "VOXFORGE-LAB"


def lab_name(name):
    return isinstance(name, str) and "voxforge" in name.casefold()


def lab_endpoint(name):
    if not lab_name(name):
        return None
    hits = re.findall(r"(?<!\w)voxforge lab (input|microphone)(?!\w)", name, re.I)
    if len(hits) != 1 or name.casefold().count("voxforge") != 1:
        return None
    return LAB, "input" if hits[0].casefold() == "input" else "output"


def virtual_audio_name(name):
    return lab_name(name) or bool(re.search(
        r"cable|loopback|virtual|виртуаль|stereo mix|стерео.?микшер|voicemeeter", name, re.I))


def lab_side(row, side):
    """48 kHz stereo is negotiated separately; don't accept legacy APIs."""
    return (lab_endpoint(row[1]) == (LAB, side)
            and "wasapi" in row[3].casefold()
            and (row[5] >= 2 and row[4] == 0 if side == "input"
                 else row[4] >= 2 and row[5] == 0))


def lab_pair(rows, source_id):
    """Unique explicitly selected physical source and one same-API pair."""
    sources = [r for r in rows if r[0] == source_id]
    if len(sources) != 1:
        return None
    source = sources[0]
    if source[4] < 1 or virtual_audio_name(source[1]) or "wasapi" not in source[3].casefold():
        return None
    # Any duplicate named endpoint on this API is ambiguous, even when its
    # capabilities are wrong. Never silently substitute another endpoint.
    candidates = [r for r in rows if r[2] == source[2] and lab_name(r[1])]
    senders = [r for r in candidates if lab_endpoint(r[1]) == (LAB, "input")]
    receivers = [r for r in candidates if lab_endpoint(r[1]) == (LAB, "output")]
    if len(candidates) != 2 or len(senders) != 1 or len(receivers) != 1:
        return None
    sender, receiver = senders[0], receivers[0]
    if len({source_id, sender[0], receiver[0]}) != 3:
        return None
    if any(sum(r[0] == i for r in rows) != 1 for i in (sender[0], receiver[0])):
        return None
    if not lab_side(sender, "input") or not lab_side(receiver, "output"):
        return None
    return sender, receiver


def confirm_lab_route(snapshot, current, source_id, output_id):
    """Compare both directions before stream start, no implicit fallback."""
    old = lab_pair(snapshot, source_id)
    new = lab_pair(current, source_id)
    if old is None or new is None or old != new or old[0][0] != output_id:
        raise ValueError("VoxForge Lab: пара WASAPI изменилась или неоднозначна. Обновите устройства.")
    before = next(r for r in snapshot if r[0] == source_id)
    after = next(r for r in current if r[0] == source_id)
    if before != after:
        raise ValueError("VoxForge Lab: микрофон изменился. Выберите его заново.")
    return new[1][1]
