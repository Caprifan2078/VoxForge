"""Offline replay of serial LIVE compute and 20 ms callback deadlines."""
import math


def replay_startup(compute_ms, hop_ms, overlap_ms, startup_hops, guard_ms=0):
    """Compare startup policies; no hardware, queue capacity or OS jitter model.

    Capture becomes available after hop + lookahead. Processing is serial.
    Publication exactly at a callback deadline is assumed available; later
    deadlines are counted hypothetically even after the first underrun.
    """
    times = list(compute_ms)
    if (type(hop_ms) is not int or hop_ms <= 0 or hop_ms % 20 or
            type(overlap_ms) is not int or not 0 <= overlap_ms <= hop_ms or overlap_ms % 20 or
            type(startup_hops) is not int or startup_hops not in (1, 2) or
            type(guard_ms) is not int or guard_ms < 0 or guard_ms % 20 or
            len(times) < startup_hops or
            any(not math.isfinite(t) or t < 0 for t in times)):
        raise ValueError("Invalid replay timing")
    ready = []
    for i, duration in enumerate(times):
        arrival = (i + 1) * hop_ms + overlap_ms
        ready.append(max(arrival, ready[-1] if ready else 0) + duration)
    startup = 20 * math.ceil((ready[startup_hops - 1] + guard_ms) / 20)
    slack = [startup + i * hop_ms - t for i, t in enumerate(ready)]
    late = [i + 1 for i, s in enumerate(slack) if s < 0]
    return {"startup_ms": startup, "late_hops": len(late),
            "first_late_hop": late[0] if late else None,
            "worst_slack_ms": round(min(slack), 3)}
