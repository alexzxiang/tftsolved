#!/usr/bin/env python3
"""Group crawled final boards into comps and write their stats in the engine's comp schema (engine/plans.py).

    python3 -I tools/riot_comps.py 18            # fit on every stored ranked Set 18 lobby, validate, write
                                                 # data/riot/TFTSet18.comps.json
    python3 -I tools/riot_comps.py 18 --sweep    # the split-half table behind SIM_MIN, MERGE and SEED_MIN

A board is a weighted unit vector (1 + items held, so itemised carries count more). Boards are grouped by k-means
under weighted Jaccard similarity (sum of minima / sum of maxima), seeded from (top trait, most-itemised unit)
signatures. Each pass assigns every board to its most similar centroid (none below SIM_MIN), recomputes the
centroids, folds a centroid into a bigger one at least MERGE similar, and from the third pass drops comps under
MIN_BOARDS. Validation is 2-fold by lobby: fit on each half, then compare the halves' labelings (adjusted Rand
index), their comps' average places (split-half reliability), and how much placement variance one half's comps
explain on the other half's boards (held-out R^2).

Riot's match API returns final boards only, so a comp's openers and levelling pace ("early", "levelling") stay empty.
"""
import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "engine")]

PLACE_SD = math.sqrt(63 / 12)        # sd of a placement: each of 1-8 once per lobby
MAX_SE = 0.15                        # half a tier: engine tiers are 0.3 places apart (linefinder.TIERS_PRIOR)
MIN_BOARDS = math.ceil((PLACE_SD / MAX_SE) ** 2)     # 234: a comp's average place to within MAX_SE at 1 SE
SEED_MIN = 20                        # boards for a signature to start a centroid (final comps barely move: --sweep)
SIM_MIN = 0.3                        # weakest board-to-comp similarity that still assigns: best held-out R^2 (--sweep)
MERGE = 0.6                          # centroids this similar are one comp: best held-out R^2 (--sweep)
PASSES = 15
FAST9_SHARE = 0.575                  # level-9+ share splitting MetaTFT's Fast 9 from Fast 8/Standard: 24 of 28 Set 19
REROLL_BASE = 4                      # rerolls roll at 4 + their cheapest 3-star's cost: 14 of 15 MetaTFT labels


def boards(set_n):
    """(static, lobby count, rows): one row per final board, without player identities."""
    from calibrate import games
    static, gs = games(set_n)
    trait = {t.get("api", t["name"]): t["name"] for t in static["traits"]}
    cost = {u["name"]: u["cost"] for u in static["units"]}
    return static, len(gs), [row(li, p, trait, cost) for li, (_, ps) in enumerate(gs) for p in ps]


def row(lobby, p, trait, cost):
    """A participant (placement, level, traits, board [(unit, stars, items)]) as a clustering row."""
    units = {}
    for u, s, its in p["board"]:
        if u not in units or len(its) > len(units[u][1]):
            units[u] = (s, its)
    v = {u: 1 + len(its) for u, (_, its) in units.items()}
    top = max((t for t in p["traits"] if t["tier_total"] > 1 and t["tier_current"] > 0),
              key=lambda t: (t["style"], t["num_units"]), default=None)
    carry = max(units, key=lambda u: (len(units[u][1]), cost.get(u, 0), units[u][0]), default=None)
    return {"lobby": lobby, "place": p["placement"], "level": p["level"], "units": units, "v": v,
            "n": sum(v.values()), "sig": (trait.get(top["name"], top["name"]) if top else None, carry)}


def sim(v, n, c, cn):
    """Weighted Jaccard of a board (v, its total n) and a centroid (c, its total cn)."""
    m = sum(min(w, c.get(u, 0.0)) for u, w in v.items())
    return m / (n + cn - m) if n + cn - m else 0.0


def centroid(members):
    c = defaultdict(float)
    for r in members:
        for u, w in r["v"].items():
            c[u] += w
    return {u: w / len(members) for u, w in c.items()}


def label(rows, cents, sim_min=SIM_MIN):
    """[(comp index or -1, best similarity, second best)] per row."""
    cn = [sum(c.values()) for c in cents]
    out = []
    for r in rows:
        s = sorted(((sim(r["v"], r["n"], c, cn[k]), k) for k, c in enumerate(cents)), reverse=True)[:2] + [(0.0, -1)] * 2
        out.append((s[0][1] if s[0][0] >= sim_min else -1, s[0][0], s[1][0]))
    return out


def fit(rows, sim_min=SIM_MIN, merge=MERGE, seed_min=SEED_MIN, min_boards=MIN_BOARDS):
    """Comp centroids, biggest first."""
    by = defaultdict(list)
    for r in rows:
        by[r["sig"]].append(r)
    cents, prev = [centroid(m) for m in by.values() if len(m) >= seed_min], None
    for p in range(PASSES):
        lab = [k for k, _, _ in label(rows, cents, sim_min)]
        groups = defaultdict(list)
        for r, k in zip(rows, lab):
            if k >= 0:
                groups[k].append(r)
        kept = []
        for k in sorted(groups, key=lambda k: -len(groups[k])):
            c = centroid(groups[k])
            if any(sim(c, sum(c.values()), d, sum(d.values())) >= merge for d in kept):
                continue                                   # a near-copy of a bigger comp: its boards move next pass
            if p >= 2 and len(groups[k]) < min_boards:
                continue                                   # too few boards for a usable average place
            kept.append(c)
        if lab == prev and len(kept) == len(cents):
            break
        cents, prev = kept, lab
    return cents


def ari(a, b):
    """Adjusted Rand index of two labelings (pairs the same / different in both, chance-corrected)."""
    c2 = lambda x: x * (x - 1) / 2                         # noqa: E731
    n = len(a)
    pairs = sum(c2(v) for v in Counter(zip(a, b)).values())
    sa, sb = sum(c2(v) for v in Counter(a).values()), sum(c2(v) for v in Counter(b).values())
    expect = sa * sb / c2(n) if n > 1 else 0.0
    top = (sa + sb) / 2 - expect
    return (pairs - expect) / top if top else 1.0


def means(rows, lab):
    g = defaultdict(list)
    for r, k in zip(rows, lab):
        g[k].append(r["place"])
    return {k: sum(v) / len(v) for k, v in g.items()}


def split_half(rows, sim_min=SIM_MIN, merge=MERGE, seed_min=SEED_MIN):
    """2-fold by lobby parity: stability and held-out value of the grouping."""
    halves = [[r for r in rows if r["lobby"] % 2 == h] for h in (0, 1)]
    cents = [fit(h, sim_min, merge, seed_min) for h in halves]
    full = [[k for k, _, _ in label(rows, c, sim_min)] for c in cents]
    both = [(x, y) for x, y in zip(*full) if x >= 0 and y >= 0]
    r2 = []
    for a, b in ((0, 1), (1, 0)):                          # comps and their places from one half, scored on the other
        avg = means(halves[a], [k for k, _, _ in label(halves[a], cents[a], sim_min)])
        pred = [avg.get(k, 4.5) for k, _, _ in label(halves[b], cents[a], sim_min)]
        r2.append(1 - sum((r["place"] - p) ** 2 for r, p in zip(halves[b], pred)) /
                  sum((r["place"] - 4.5) ** 2 for r in halves[b]))
    # each half-A comp's twin in half B (most similar centroid), each place measured on its own half
    own = [means(h, [k for k, _, _ in label(h, c, sim_min)]) for h, c in zip(halves, cents)]
    tw = [(own[0][i], own[1][max(range(len(cents[1])), key=lambda j: sim(a, sum(a.values()), cents[1][j],
                                                                          sum(cents[1][j].values())))])
          for i, a in enumerate(cents[0]) if cents[1]]
    r = corr(tw)
    return {"comps": [len(c) for c in cents], "ari": round(ari(*zip(*both)), 3) if both else 0.0,
            "heldout_r2": round(sum(r2) / 2, 4), "place_r": round(r, 3),
            "place_reliability": round(2 * r / (1 + r), 3) if r > -1 else None}


def corr(xy):
    n = len(xy)
    if n < 3:
        return 0.0
    mx, my = sum(x for x, _ in xy) / n, sum(y for _, y in xy) / n
    sxy = sum((x - mx) * (y - my) for x, y in xy)
    sx, sy = math.sqrt(sum((x - mx) ** 2 for x, _ in xy)), math.sqrt(sum((y - my) ** 2 for _, y in xy))
    return sxy / (sx * sy) if sx and sy else 0.0


def item_names():
    f = ROOT / "data" / "raw" / "cdragon" / "tft_latest.json"
    return {i["apiName"]: i["name"] for i in json.loads(f.read_text())["items"] if i.get("apiName")} if f.exists() else {}


def describe(static, rows, lab, lobbies, names=None):
    """Comp records in engine/plans.py's pbe_comps schema, best average place first."""
    from linefinder import tier_of
    names = names or {}
    cost = {u["name"]: u["cost"] for u in static["units"]}
    groups = defaultdict(list)
    for r, k in zip(rows, lab):
        if k >= 0:
            groups[k].append(r)
    out, taken = [], set()
    for m in sorted(groups.values(), key=len, reverse=True):
        n = len(m)
        seen, held, stars, builds = Counter(), Counter(), defaultdict(Counter), defaultdict(Counter)
        for r in m:
            for u, (s, its) in r["units"].items():
                seen[u] += 1
                stars[u][s] += 1
                held[u] += len(its)
                if len(its) == 3:
                    builds[u][tuple(sorted(its))] += 1
        size = sorted(len(r["units"]) for r in m)[n // 2]
        units = [u for u, _ in seen.most_common(size)]                       # defining units first
        carries = sorted((u for u in units if sum(builds[u].values()) * 2 >= seen[u]),   # a full build on most boards
                         key=lambda u: -held[u] / seen[u])[:3]
        trait = Counter(r["sig"][0] for r in m).most_common(1)[0][0]
        name = next(f"{trait} {u}" for u in carries + units + [str(len(out))] if f"{trait} {u}" not in taken)
        taken.add(name)
        board = [{"unit": u, "stars": stars[u].most_common(1)[0][0],
                  "items": [names.get(i, i) for i in builds[u].most_common(1)[0][0]] if u in carries else []}
                 for u in units]
        threes = [cost[b["unit"]] for b in board if b["stars"] == 3 and cost.get(b["unit"], 9) <= 3]
        levels = Counter(r["level"] for r in m)
        nine = sum(v for lv, v in levels.items() if lv >= 9) / n
        avg = sum(r["place"] for r in m) / n
        out.append({"tier": tier_of(avg), "name": name,
                    "style": f"lvl {REROLL_BASE + min(threes)}" if threes else "Fast 9" if nine >= FAST9_SHARE else "Fast 8",
                    "units": units, "avg_place": round(avg, 2), "pick_rate": round(n / lobbies, 3),
                    "win_rate": round(sum(r["place"] == 1 for r in m) / n, 3),
                    "top4_rate": round(sum(r["place"] <= 4 for r in m) / n, 3), "games": n,
                    "board": board, "early": [], "levelling": [],
                    "final_level_share": {str(lv): round(v / n, 3) for lv, v in sorted(levels.items())}})
    return sorted(out, key=lambda c: c["avg_place"])


def sweep(rows):
    print(f"{'sim_min':>7} {'merge':>5}  comps(halves)  ARI    held-out R2  place r")
    for s in (0.2, 0.3, 0.4):
        for m in (0.5, 0.6, 0.7):
            v = split_half(rows, s, m)
            print(f"{s:7} {m:5}  {str(v['comps']):13}  {v['ari']:.3f}  {v['heldout_r2']:.4f}       {v['place_r']:.3f}")
    base = [k for k, _, _ in label(rows, fit(rows))]
    for seed in (10, 40):
        other = [k for k, _, _ in label(rows, fit(rows, seed_min=seed))]
        print(f"seed_min {seed} vs {SEED_MIN}: ARI {ari(base, other):.3f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set", type=int)
    ap.add_argument("--sweep", action="store_true")
    a = ap.parse_args()
    static, lobbies, rows = boards(a.set)
    if not rows:
        sys.exit(f"no stored ranked Set {a.set} lobbies: run tools/crawl.py first")
    if a.sweep:
        return sweep(rows)
    cents = fit(rows)
    lab = label(rows, cents)
    on = [(s1, s2) for k, s1, s2 in lab if k >= 0]
    check = split_half(rows) | {
        "boards": len(rows), "lobbies": lobbies, "min_boards": MIN_BOARDS,
        "coverage": round(len(on) / len(rows), 3),
        "cohesion": round(sum(s1 for s1, _ in on) / len(on), 3),                  # mean similarity to own comp
        "margin": round(sum((s1 - s2) / s1 for s1, s2 in on) / len(on), 3)}      # silhouette-style, 0-1
    comps = describe(static, rows, [k for k, _, _ in lab], lobbies, item_names())
    out = ROOT / "data" / "riot" / f"TFTSet{a.set}.comps.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"_source": "tools/riot_comps.py on ranked lobbies from tools/crawl.py (Riot API)",
                               "_validation": check, "comps": comps}, indent=1))
    for c in comps:
        print(f"{c['tier']:3} {c['name']:28} {c['style']:7} place {c['avg_place']:.2f}  top4 {c['top4_rate']:.2f}  "
              f"{c['pick_rate']:.2f}/lobby  {', '.join(c['units'][:6])}")
    print(json.dumps(check))
    print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
