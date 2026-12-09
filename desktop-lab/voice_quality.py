"""Pinned stock retunes, with an explicit latest-before reference for each voice."""
BASELINE=(
    ("Космический шлем",4,-3,1,0,3),
    ("Йода · стиль",4,3,-5,0,7),
    ("Бэтмен · стиль",4,-5,-4,0,7),
    ("GLaDOS · стиль",4,4,2,0,1),
    ("Робот",4,-2,-1,0,1),
    ("Инопланетянин",4,7,3,0,1),
    ("Киборг",4,-5,2,0,1),
    ("Космоопера · лорд",4,-6,-2,0,1),
    ("Санс · стиль",4,-6,2,0,3),
)
EXPECTED_EFFECT=(10,12,12,11,13,13,11,11,14)

# Third pass: change pitch/formants only; retain effects and native mode.
ROUND3=(
    (("Санс · стиль",4,-6,2,0,14),("Санс · стиль",4,-4,0,0,14)),
    (("Йода · стиль",4,3,-5,0,12),("Йода · стиль",4,2,-3.5,0,12)),
    (("Голлум · стиль",4,4,-5,0,5),("Голлум · стиль",4,3,-3,0,5)),
    (("Миньон · стиль",4,11,5,0,0),("Миньон · стиль",4,9,4,0,0)),
    (("Губка Боб · стиль",4,10,4,0,0),("Губка Боб · стиль",4,8,2.5,0,0)),
)

# Fourth pass: independently compare parameter changes and one effect change.
ROUND4=(
    (("Гелий",4,12,6,0,0),("Гелий",4,10,5.5,0,0)),
    (("Гоблин",4,5,-4,0,0),("Гоблин",4,5,-3,0,0)),
    (("Шрек · стиль",4,-3,-4,0,0),("Шрек · стиль",4,-2.5,-3.5,0,0)),
    (("Чародей",4,1,-2,0,4),("Чародей",4,1,-2,0,13)),
)

def retuned_pairs(catalog):
    from features import validate_preset
    by_name={v[0]:validate_preset(v) for v in catalog}
    if len(by_name)!=len(catalog):raise ValueError("duplicate catalog name")
    pairs={old[0]:(validate_preset(old),validate_preset(old[:-1]+(effect,))) for old,effect in zip(BASELINE,EXPECTED_EFFECT)}
    for before,after in ROUND3+ROUND4:
        before=validate_preset(before);after=validate_preset(after)
        changed_parameters=before[2:4]!=after[2:4]
        changed_effect=before[5]!=after[5]
        if before[:2]!=after[:2] or before[4]!=after[4] or changed_parameters==changed_effect:
            raise ValueError("retune must change parameters or effect, not both")
        if before[0] in pairs and pairs[before[0]][1]!=before:
            raise ValueError("previous verified tuning drift: "+before[0])
        pairs[before[0]]=(before,after)
    for name,(_,expected) in pairs.items():
        if by_name.get(name)!=expected:raise ValueError("retune scope changed: "+name)
    return list(pairs.values())


def latest_retuned_pairs(catalog):
    """Only the current four adjustments, versus previous verified factory settings."""
    pairs={before[0]:(before,after) for before,after in retuned_pairs(catalog)}
    return [pairs[before[0]] for before,_ in ROUND4]


def find_retune(preset,catalog):
    from features import validate_preset
    p=validate_preset(preset)
    return next(((before,after) for before,after in retuned_pairs(catalog) if after==p),None)
