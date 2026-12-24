"""Comp grouping (tools/riot_comps.py) on synthetic boards: three known comps plus random boards. No match data.

    python3 -I tests/test_riot_comps.py
"""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "engine")]
import riot_comps as R  # noqa: E402

# similarity and agreement measures
v = {"A": 4, "B": 1}
assert R.sim(v, 5, v, 5) == 1.0 and R.sim(v, 5, {"C": 1}, 1) == 0.0
assert abs(R.sim(v, 5, {"A": 2, "B": 1}, 3) - 3 / 5) < 1e-9           # (2 + 1) / (4 + 1)
assert R.ari([0, 0, 1, 1], [5, 5, 7, 7]) == 1.0                        # same partition, other names
assert abs(R.ari([0, 1] * 200, [0] * 200 + [1] * 200)) < 0.05          # unrelated partitions

# three comps: a 1-cost reroll, a fast 9 (5-cost carry, level 9) and a fast 8; each board swaps one unit at random
rng = random.Random(0)
pool = [f"u{i}" for i in range(30)]
cost = {u: 1 + i % 5 for i, u in enumerate(pool)}
comps = {"Alpha": (pool[0:8], "u0", 3, (7, 8)), "Beta": (pool[10:19], "u14", 2, (9, 9, 9, 9, 8)),
         "Gamma": (pool[20:28], "u21", 2, (8,))}
truth, rows = [], []
for k, (name, (units, carry, stars, levels)) in enumerate(comps.items()):
    for i in range(300):
        us = list(units)
        us[rng.randrange(1, len(us))] = rng.choice([u for u in pool if u not in units])
        board = [(u, stars if u == carry else 2, [f"I_{name}"] * 3 if u == carry else []) for u in us]
        p = {"placement": 1 + (i + k) % 8, "level": rng.choice(levels), "board": board,
             "traits": [{"name": name, "num_units": 4, "style": 2, "tier_current": 2, "tier_total": 3}]}
        rows.append(R.row(len(rows) // 8, p, {}, cost))
        truth.append(k)
for _ in range(150):                                                   # boards that fit no comp
    p = {"placement": 8, "level": 7, "traits": [], "board": [(u, 1, []) for u in rng.sample(pool, 8)]}
    rows.append(R.row(len(rows) // 8, p, {}, cost))
    truth.append(-1)

cents = R.fit(rows, min_boards=100)
lab = [k for k, _, _ in R.label(rows, cents)]
assert len(cents) == 3, len(cents)
assert R.ari([lab[i] for i, t in enumerate(truth) if t >= 0], [t for t in truth if t >= 0]) > 0.95
assert sum(lab[i] == -1 for i, t in enumerate(truth) if t < 0) >= 140   # random boards stay unassigned

out = {c["name"]: c for c in R.describe({"units": [{"name": u, "cost": c} for u, c in cost.items()]},
                                       rows, lab, len(rows) // 8, {"I_Alpha": "Alpha Blade"})}
assert set(out) == {"Alpha u0", "Beta u14", "Gamma u21"}, set(out)      # top trait + main carry
assert out["Alpha u0"]["style"] == "lvl 5"                              # 3-star 1-cost carry: rolls at 4 + 1
assert out["Beta u14"]["style"] == "Fast 9" and out["Gamma u21"]["style"] == "Fast 8"
a = out["Alpha u0"]
assert a["board"][0] == {"unit": "u0", "stars": 3, "items": ["Alpha Blade"] * 3}
assert a["units"][0] == "u0" and len(a["units"]) == 8 and 300 <= a["games"] <= 310
assert a["pick_rate"] == round(a["games"] / (len(rows) // 8), 3)              # players per lobby
assert abs(sum(a["final_level_share"].values()) - 1) < 0.01

# the engine's comp schema (engine/plans.py pbe_comps / pbe_plans)
KEYS = {"tier", "name", "style", "units", "avg_place", "pick_rate", "win_rate", "board", "early", "levelling",
        "final_level_share"}
assert all(KEYS <= set(c) for c in out.values())
f = ROOT / "data" / "riot" / "TFTSet18.comps.json"                     # the real fit, if built on this machine
if f.exists():
    real = json.loads(f.read_text())
    assert all(KEYS <= set(c) and c["style"].split() for c in real["comps"])
    assert real["_validation"]["coverage"] > 0.8 and real["_validation"]["ari"] > 0.9
print("ok")
