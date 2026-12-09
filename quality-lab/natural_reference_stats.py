"""Paired utterance statistics; no model dependencies or speaker-level claims."""
from collections import Counter
from random import Random


def paired_stats(rows, method):
    groups = {"0": [], "1": []}
    seen = set()
    if method == "stock" or not rows:
        raise ValueError("Missing candidate or utterances")
    for row in rows:
        key, gender, words = row["row"], row["gender"], row["words"]
        if key in seen or gender not in groups or type(words) is not int or words <= 0:
            raise ValueError("Invalid or repeated utterance")
        seen.add(key)
        errors = []
        for name in ("stock", method):
            hits = [c["word_errors"] for c in row["conditions"] if c["method"] == name]
            if len(hits) != 1 or type(hits[0]) is not int or hits[0] < 0:
                raise ValueError("Invalid paired condition")
            errors.append(hits[0])
        groups[gender].append((words, errors[0], errors[1]))
    pairs = groups["0"] + groups["1"]
    deltas = [c-s for _,s,c in pairs]
    words = sum(w for w,_,_ in pairs)
    observed = sum(deltas)
    # Exact randomization distribution, counting sign assignments by integer sum.
    dist = Counter({0:1})
    for d in deltas:
        updated = Counter()
        for k,n in dist.items():
            updated[k+d] += n
            updated[k-d] += n
        dist = updated
    p = sum(n for k,n in dist.items() if abs(k) >= abs(observed)) / (2**len(pairs))
    rng = Random(20261209)
    draws = []
    for _ in range(4000):
        sample = [rng.choice(g) for g in groups.values() for _ in g]
        draws.append(sum(c-s for _,s,c in sample)/sum(w for w,_,_ in sample))
    draws.sort()
    by_gender = {}
    for name,g in groups.items():
        n = sum(w for w,_,_ in g)
        s = sum(s for _,s,_ in g)
        c = sum(c for _,_,c in g)
        by_gender[name] = {"clips":len(g),"words":n,"stock_errors":s,
                           "candidate_errors":c,"delta_wer":(c-s)/n if n else None}
    return {"clips":len(pairs),"words":words,"delta_word_errors":observed,
            "delta_wer":observed/words,"exact_two_sided_p":p,
            "bootstrap_95_delta_wer":[draws[100],draws[3899]],
            "improved":sum(d<0 for d in deltas),"tied":deltas.count(0),
            "worse":sum(d>0 for d in deltas),"by_gender":by_gender,
            "scope":"Utterance-level pairs; speaker independence unverified; unadjusted exploratory p-value."}
