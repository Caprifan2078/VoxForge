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



def replay_callback(compute_ms, payloads, config, channels, *, low_latency=False):
    """Run the actual AudioBuffers.exchange on a deterministic callback clock.

    Reuse already converted PCM; publish at the recorded serial compute
    completion times. Capture-side worker backlog, driver/OS jitter and
    callback gain processing are not modelled. Stop after the last expected
    sample, not an artificial end-of-file underrun.
    """
    import queue
    from streaming import AudioBuffers, BLOCK

    times = list(compute_ms)
    payloads = tuple(payloads)
    if (len(times) < 2 or len(times) != len(payloads) or
            any(not math.isfinite(t) or t < 0 for t in times)):
        raise ValueError("Invalid callback trace")
    buffers = AudioBuffers(channels, config, low_latency=low_latency)
    hop_bytes = config.device_hop * channels * 2
    if any(not isinstance(p, bytes) or len(p) != hop_bytes for p in payloads):
        raise ValueError("Invalid PCM payload")
    ready = []
    for i, duration in enumerate(times):
        arrival = (i + 1) * config.hop_ms + config.overlap_ms
        ready.append(max(arrival, ready[-1] if ready else 0) + duration)

    blocks_per_hop = config.device_hop // BLOCK
    expected_blocks = len(payloads) * blocks_per_hop
    # Deliberately nonzero input to detect a dry-audio leak on failure.
    capture = b"\x22\x33" * BLOCK
    output = bytearray(BLOCK * channels * 2)
    published = 0
    startup = None
    peak_queue = 0
    error = None
    stopped_at = None
    bound = 20 * math.ceil(ready[-1] / 20) + len(times) * config.hop_ms + 1000
    for tick in range(20, bound + 1, 20):
        while published < len(ready) and ready[published] <= tick:
            try:
                buffers.output.put_nowait(payloads[published])
            except queue.Full:
                error = "Output backlog; stopped"
                stopped_at = tick
                break
            published += 1
            peak_queue = max(peak_queue, buffers.output.qsize())
        if error:
            break
        before = buffers.played_blocks
        ok = buffers.exchange(capture, output, BLOCK)
        if not ok:
            if any(output):
                raise AssertionError("Callback emitted audio on failure")
            error = buffers.error
            stopped_at = tick
            break
        buffers.input.get_nowait()
        if buffers.played_blocks != before:
            if startup is None:
                startup = tick
            hop, block = divmod(before, blocks_per_hop)
            start = block * len(output)
            if bytes(output) != payloads[hop][start:start + len(output)]:
                raise AssertionError("Callback changed, repeated or dropped PCM")
        elif any(output):
            raise AssertionError("Callback emitted audio before startup")
        if buffers.played_blocks == expected_blocks:
            break
    completed = buffers.played_blocks == expected_blocks
    if not completed and error is None:
        raise AssertionError("Callback replay exceeded bounded timeline")
    return {"startup_ms": startup, "completed": completed,
            "played_blocks": buffers.played_blocks,
            "expected_blocks": expected_blocks, "peak_output_queue": peak_queue,
            "error": error, "stopped_at_ms": stopped_at}
