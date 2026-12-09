"""Pinned pre-retune baseline. Four original presets; no new catalog entries."""
BASELINE=(
    ("Космический шлем",4,-3,1,0,3),
    ("Йода · стиль",4,3,-5,0,7),
    ("Бэтмен · стиль",4,-5,-4,0,7),
    ("GLaDOS · стиль",4,4,2,0,1),
)
EXPECTED_EFFECT=(10,12,12,11)

def retuned_pairs(catalog):
    from features import validate_preset
    by_name={v[0]:validate_preset(v) for v in catalog}
    if len(by_name)!=len(catalog):raise ValueError("duplicate catalog name")
    pairs=[]
    for old,effect in zip(BASELINE,EXPECTED_EFFECT):
        new=by_name[old[0]]
        if new[:-1]!=old[:-1] or new[-1]!=effect:raise ValueError("retune scope changed: "+old[0])
        pairs.append((validate_preset(old),new))
    return pairs
